"""The current year's NRC workbook before the Center posts it (ingest/fed_nrc.py, ingest/fed_nrc_farm_waste.py).

On 2027-01-01 the Center answered CY27.xlsx with HTTP 200 and a placeholder: a valid workbook of 8,190 bytes holding
three default worksheets (Sheet1 to Sheet3) and none of the Center's, Last-Modified 2024-04-18. Sheet1 holds one row
with one cell, the shared string "No Data"; Sheet2 and Sheet3 hold no row. For the current year,
while it has never been read complete, that answer and HTTP 404 mean not posted yet; every other fault stays a fault.
"""
from datetime import UTC, datetime, timedelta
import io
import json
import zipfile

import pytest
import requests
from test_fed_nrc import N, rows, workbook as sheets_given
from test_fed_nrc_farm_waste import F, Host, paths, row, workbook

JAN = datetime(2027, 1, 1, 5, tzinfo=UTC)
SAVED_ERROR = 'ValueError: NRC workbook is incomplete or empty'
MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
RELS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'


NO_DATA = (f'<worksheet xmlns="{MAIN}"><sheetData><row r="1" spans="1:1"><c r="A1" t="s"><v>0</v></c></row>'
           '</sheetData></worksheet>')
EMPTY = f'<worksheet xmlns="{MAIN}"><sheetData/></worksheet>'


def placeholder(bodies=None) -> bytes:
    """The placeholder's shape: three default worksheets, Sheet1 with the one cell "No Data", the others empty.
    bodies: a worksheet's body by number in place of that (None leaves the worksheet out of the zip)."""
    bodies = {1: NO_DATA, 2: EMPTY, 3: EMPTY, **(bodies or {})}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr('_rels/.rels', f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" Target="xl/workbook.xml"/>'
                   '</Relationships>')
        z.writestr('xl/workbook.xml', f'<workbook xmlns="{MAIN}" xmlns:r="{RELS}"><sheets>' + ''.join(
            f'<sheet name="Sheet{i}" sheetId="{i}" r:id="rId{i}"/>' for i in (1, 2, 3)) + '</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', f'<Relationships xmlns="{PKG}">' + ''.join(
            f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>' for i in (1, 2, 3)) + '</Relationships>')
        for i in (1, 2, 3):
            body = bodies[i]
            if body is not None:
                z.writestr(f'xl/worksheets/sheet{i}.xml', body)
        z.writestr('xl/sharedStrings.xml', f'<sst xmlns="{MAIN}" count="1" uniqueCount="1"><si><t>No Data</t></si>'
                   '</sst>')
    return buf.getvalue()


def some_sheets(report) -> bytes:
    """A workbook holding two of the Center's five worksheets."""
    return sheets_given({k: v for k, v in report.items() if k in ('CALLS', 'INCIDENT_COMMONS')})


def missing_body():
    return placeholder({2: None})


def malformed_body():
    return placeholder({2: f'<worksheet xmlns="{MAIN}"><sheetData><row>'})


def a_second_row():
    return placeholder({2: f'<worksheet xmlns="{MAIN}"><sheetData><row r="1"/></sheetData></worksheet>'})


def a_second_cell():
    return placeholder({1: NO_DATA.replace('</row>', '<c r="B1" t="s"><v>0</v></c></row>')})


def renamed(report):
    """A populated workbook whose five worksheets were renamed Sheet1 to Sheet5."""
    return sheets_given({f'Sheet{i}': report[n] for i, n in enumerate(N.SHEETS, 1)})


NOT_PLACEHOLDERS = [missing_body, malformed_body, a_second_row, a_second_cell, lambda: renamed(rows(seq='1500001'))]
NOT_PLACEHOLDER_IDS = ['missing worksheet', 'malformed worksheet', 'a second row', 'a second cell', 'renamed worksheets']


def not_found():
    response = requests.Response()
    response.status_code = 404
    return requests.HTTPError('404 Client Error', response=response)


def test_the_placeholder_holds_none_of_the_centers_worksheets():
    with pytest.raises(ValueError, match='incomplete or empty') as placeholder_error:
        N.read_workbook(placeholder())
    assert placeholder_error.value.worksheets_found == 0 and placeholder_error.value.placeholder is True
    for book in NOT_PLACEHOLDERS:
        with pytest.raises(ValueError, match='incomplete or empty') as other:
            N.read_workbook(book())
        assert other.value.worksheets_found == 0 and other.value.placeholder is False
    with pytest.raises(ValueError, match='incomplete or empty') as partial_error:
        N.read_workbook(some_sheets(rows()))
    assert partial_error.value.worksheets_found == 2
    with pytest.raises(Exception) as not_a_workbook:
        N.read_workbook(b'<html>enable JavaScript</html>')
    assert getattr(not_a_workbook.value, 'worksheets_found', None) is None


# The sewage reader (fed_nrc)

class Center:
    """The host by year: a body, or an exception to raise (2026's workbook unless given). Records each year asked."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, year, headers):
        self.calls.append(year)
        a = self.answers.get(year) or workbook([rows()])
        if isinstance(a, Exception):
            raise a
        return 200, a, {'ETag': f'"cy{year}"', 'Last-Modified': 'Thu, 18 Apr 2024 13:37:25 GMT'}


@pytest.fixture
def kept(monkeypatch):
    """The raw copies the sewage reader saves, by name."""
    saved = []

    class Kept:
        def __init__(self, name):
            self.name = name

    def save_raw(source_id, content, name):
        saved.append(name)
        return Kept(f'20270101T050000Z.{name}')
    monkeypatch.setattr(N, 'save_raw', save_raw)
    return saved


def held(tmp_path, years):
    """A held state and events file: 2026 read complete, plus the given years' caches."""
    out, state = tmp_path / 'events.json', tmp_path / 'state.json'
    record = N.to_record(rows(), 2026, '2026-12-27T15:09:30Z')
    out.write_text(json.dumps({'source_id': N.SOURCE_ID, 'ok': True, 'last_ok_at': '2026-12-27T15:09:30Z',
                               'records': [record]}))
    state.write_text(json.dumps({'backfill_requested': True, 'years': {'2026': {'complete': True, 'checked_at': '2026-12-27T15:09:30Z',
                                                    'etag': '"cy2026"'}, **years}}))
    return out, state


def sewage_run(tmp_path, center, now, capsys=None):
    out, state = tmp_path / 'events.json', tmp_path / 'state.json'
    code = N.run(['--since-year', '2026'], fetch=center, now=now, out_path=out, state_path=state,
                 sleep=lambda s: None)
    line = capsys.readouterr().out.strip() if capsys else None
    return code, json.loads(out.read_text()), json.loads(state.read_text()), line


@pytest.mark.parametrize('answer', [placeholder, not_found], ids=['placeholder', '404'])
def test_sewage_the_current_year_not_posted_yet(tmp_path, kept, capsys, answer):
    held(tmp_path, {})
    center = Center({2027: answer()})
    code, doc, state, line = sewage_run(tmp_path, center, JAN, capsys)
    assert code == 0 and center.calls == [2027]
    assert line == f'{N.SOURCE_ID}: 1 reports; years read []; 0 errors; 0 annual files missing; 2027 not posted yet'
    year = state['years']['2027']
    assert year['not_posted_at'] == '2027-01-01T05:00:00Z' and 'error' not in year and not year.get('complete')
    assert datetime.fromisoformat(year['retry_after']) == JAN + N.NOT_POSTED_RETRY
    assert doc['ok'] and not doc.get('error') and doc['meta']['missing_years'] == [] and state['errors'] == []
    assert len(doc['records']) == 1 and kept == [] and 'raw_file' not in year
    center.calls.clear()
    sewage_run(tmp_path, center, JAN + timedelta(hours=1))
    assert center.calls == []
    sewage_run(tmp_path, center, JAN + timedelta(days=1, minutes=1))
    assert center.calls == [2027]


def test_sewage_a_placeholder_for_a_year_read_complete_before_is_a_fault(tmp_path, kept):
    held(tmp_path, {'2027': {'complete': True, 'checked_at': '2027-01-01T01:00:00Z', 'etag': '"old"'}})
    center = Center({2027: placeholder()})
    code, doc, state, _ = sewage_run(tmp_path, center, JAN + timedelta(days=7, hours=1))
    year = state['years']['2027']
    assert code == 1 and year['error'] == SAVED_ERROR and 'not_posted_at' not in year
    assert datetime.fromisoformat(year['retry_after']) == JAN + timedelta(days=14, hours=1)
    assert not doc['ok'] and '2027.xlsx' not in kept


def test_sewage_a_placeholder_for_the_year_before_in_january_is_a_fault(tmp_path, kept):
    held(tmp_path, {})
    state_path = tmp_path / 'state.json'
    state = json.loads(state_path.read_text())
    state['years']['2026']['checked_at'] = '2026-12-20T00:00:00Z'    # due in January's weekly check
    state['years']['2027'] = {'not_posted_at': '2027-01-01T00:00:00Z', 'retry_after': '2027-01-02T00:00:00+00:00'}
    state_path.write_text(json.dumps(state))
    center = Center({2026: placeholder()})
    code, doc, state, _ = sewage_run(tmp_path, center, JAN)
    assert center.calls == [2026] and code == 1
    assert state['years']['2026']['error'] == SAVED_ERROR and 'not_posted_at' not in state['years']['2026']
    assert not doc['ok'] and len(doc['records']) == 1


def test_sewage_a_workbook_with_some_of_the_centers_worksheets_is_a_fault_and_waits_a_week(tmp_path, kept):
    held(tmp_path, {})
    center = Center({2027: some_sheets(rows(seq='1500001'))})
    code, doc, state, _ = sewage_run(tmp_path, center, JAN)
    year = state['years']['2027']
    assert code == 1 and year['error'] == SAVED_ERROR and year['worksheets_found'] == 2
    assert datetime.fromisoformat(year['retry_after']) == JAN + N.FAILED_RETRY and 'not_posted_at' not in year
    center.calls.clear()
    sewage_run(tmp_path, center, JAN + timedelta(hours=1))
    assert center.calls == []                                   # the saved fault is not asked again each hour


def test_sewage_the_fault_saved_on_january_1_is_cleared_at_the_first_run(tmp_path, kept, capsys):
    held(tmp_path, {'2027': {'last_attempt_at': '2027-01-01T00:48:39Z', 'error': SAVED_ERROR,
                             'retry_after': '2027-01-08T00:48:39.140019+00:00'}})
    center = Center({2027: placeholder()})
    code, doc, state, line = sewage_run(tmp_path, center, JAN, capsys)
    assert center.calls == [2027] and code == 0 and doc['ok'] and line.endswith('; 2027 not posted yet')
    year = state['years']['2027']
    assert 'error' not in year and year['not_posted_at'] and state['errors'] == []
    assert datetime.fromisoformat(year['retry_after']) == JAN + N.NOT_POSTED_RETRY


def test_sewage_the_real_workbook_afterwards_is_read(tmp_path, kept, capsys):
    held(tmp_path, {})
    center = Center({2027: placeholder()})
    sewage_run(tmp_path, center, JAN)
    center.answers[2027] = workbook([rows(seq='1500001')])
    code, doc, state, line = sewage_run(tmp_path, center, JAN + timedelta(days=1, hours=1), capsys)
    year = state['years']['2027']
    assert code == 0 and year['complete'] and 'not_posted_at' not in year and 'worksheets_found' not in year
    assert line.endswith('years read [2027]; 0 errors; 0 annual files missing')
    assert sorted(r['source_record_id'] for r in doc['records']) == ['1456581', '1500001']
    assert kept == ['2027.xlsx'] and year['raw_file'] == '20270101T050000Z.2027.xlsx'


@pytest.mark.parametrize('answer', NOT_PLACEHOLDERS, ids=NOT_PLACEHOLDER_IDS)
def test_sewage_a_workbook_with_none_of_the_centers_worksheets_that_is_no_placeholder_is_a_fault(tmp_path, kept,
                                                                                              capsys, answer):
    held(tmp_path, {})
    code, doc, state, line = sewage_run(tmp_path, Center({2027: answer()}), JAN, capsys)
    year = state['years']['2027']
    assert code == 1 and year['error'] == SAVED_ERROR and year['worksheets_found'] == 0 and 'not_posted_at' not in year
    assert datetime.fromisoformat(year['retry_after']) == JAN + N.FAILED_RETRY
    assert not doc['ok'] and doc['meta']['missing_years'] == [2027] and line.endswith('1 annual files missing')
    assert kept == []


def test_sewage_a_fault_after_not_posted_counts_as_missing_and_a_placeholder_after_it_is_not_posted(tmp_path, kept,
                                                                                                  capsys):
    held(tmp_path, {})
    center = Center({2027: placeholder()})
    sewage_run(tmp_path, center, JAN)
    center.answers[2027] = some_sheets(rows(seq='1500001'))
    code, doc, state, line = sewage_run(tmp_path, center, JAN + timedelta(days=1, hours=1), capsys)
    assert code == 1 and state['years']['2027']['error'] == SAVED_ERROR
    assert doc['meta']['missing_years'] == [2027] and line.endswith('; 1 errors; 1 annual files missing')
    center.answers[2027] = placeholder()
    code, doc, state, line = sewage_run(tmp_path, center, JAN + timedelta(days=8, hours=2), capsys)
    assert code == 0 and 'error' not in state['years']['2027'] and doc['ok'] and doc['meta']['missing_years'] == []
    assert line.endswith('; 0 errors; 0 annual files missing; 2027 not posted yet')


# The farm waste reader (fed_nrc_farm_waste)

def farm_held(tmp_path, years_2027=None):
    """A farm state with every year from 2000 read complete on Dec. 30 (none due on Jan. 1), plus 2027's cache."""
    host = Host({2026: workbook([row()])})
    F.run([], fetch=host, now=datetime(2026, 12, 30, 5, tzinfo=UTC), **paths(tmp_path))
    state_path = tmp_path / 'state.json'
    if years_2027 is not None:
        state = json.loads(state_path.read_text())
        state['years']['2027'] = years_2027
        state_path.write_text(json.dumps(state))
    host.calls.clear()
    return host


def farm_run(tmp_path, host, now, capsys=None):
    capsys and capsys.readouterr()
    code = F.run([], fetch=host, now=now, **paths(tmp_path))
    line = capsys.readouterr().out.strip() if capsys else None
    return (code, json.loads((tmp_path / 'events.json').read_text()),
            json.loads((tmp_path / 'state.json').read_text()), line)


@pytest.mark.parametrize('answer', [placeholder, not_found], ids=['placeholder', '404'])
def test_farm_the_current_year_not_posted_yet(tmp_path, capsys, answer):
    host = farm_held(tmp_path)
    a = answer()
    if isinstance(a, Exception):
        host.fail = {2027: a}
    else:
        host.books[2027] = a
    code, doc, state, line = farm_run(tmp_path, host, JAN, capsys)
    assert code == 0 and [y for y, _ in host.calls] == [2027]
    assert line.startswith(f"{F.SOURCE_ID}: 1 records (1 callers' reports); years read [], from the sewage "
                           "reader's copies []; ")
    assert line.endswith('s; 0 years missing; 2027 not posted yet')
    year = state['years']['2027']
    assert year['not_posted_at'] == '2027-01-01T05:00:00Z' and 'error' not in year and not year.get('complete')
    assert datetime.fromisoformat(year['retry_after']) == JAN + F.NOT_POSTED_RETRY
    assert doc['ok'] and doc['meta']['missing_years'] == [] and len(doc['records']) == 1
    host.calls.clear()
    farm_run(tmp_path, host, JAN + timedelta(hours=1))
    assert 2027 not in [y for y, _ in host.calls]
    host.books[2027] = placeholder()
    farm_run(tmp_path, host, JAN + timedelta(days=1, minutes=1))
    assert 2027 in [y for y, _ in host.calls]


def test_farm_a_placeholder_for_a_year_read_complete_before_is_a_fault(tmp_path):
    host = farm_held(tmp_path)
    host.books[2027] = workbook([row(seq='1500001')])
    farm_run(tmp_path, host, JAN)
    host.books[2027] = placeholder()
    code, doc, state, _ = farm_run(tmp_path, host, JAN + timedelta(days=9))
    year = state['years']['2027']
    assert code == 1 and year['error'] == SAVED_ERROR and year['complete'] and 'not_posted_at' not in year
    assert datetime.fromisoformat(year['retry_after']) == JAN + timedelta(days=9) + N.FAILED_RETRY
    assert not doc['ok'] and '1500001' in state['candidates']


def test_farm_a_placeholder_for_the_year_before_in_january_is_a_fault(tmp_path):
    host = farm_held(tmp_path, {'not_posted_at': '2027-01-01T00:00:00Z', 'retry_after': '2027-01-12T00:00:00+00:00'})
    host.books[2026] = placeholder()
    code, doc, state, _ = farm_run(tmp_path, host, datetime(2027, 1, 8, 6, tzinfo=UTC))   # 2026 due again
    assert [y for y, _ in host.calls] == [2026] and code == 1
    assert state['years']['2026']['error'] == SAVED_ERROR and 'not_posted_at' not in state['years']['2026']
    assert not doc['ok'] and len(doc['records']) == 1


def test_farm_a_workbook_with_some_of_the_centers_worksheets_is_a_fault_and_waits_a_week(tmp_path):
    host = farm_held(tmp_path)
    host.books[2027] = some_sheets(row(seq='1500001'))
    code, doc, state, _ = farm_run(tmp_path, host, JAN)
    year = state['years']['2027']
    assert code == 1 and year['error'] == SAVED_ERROR and year['worksheets_found'] == 2
    assert datetime.fromisoformat(year['retry_after']) == JAN + N.FAILED_RETRY and 'not_posted_at' not in year
    host.calls.clear()
    farm_run(tmp_path, host, JAN + timedelta(hours=1))
    assert 2027 not in [y for y, _ in host.calls]


def test_farm_the_fault_saved_on_january_1_is_cleared_at_the_first_run(tmp_path, capsys):
    host = farm_held(tmp_path, {'last_attempt_at': '2027-01-01T00:48:41Z', 'error': SAVED_ERROR,
                                'retry_after': '2027-01-08T00:48:41.862359+00:00'})
    host.books[2027] = placeholder()
    code, doc, state, line = farm_run(tmp_path, host, JAN, capsys)
    assert [y for y, _ in host.calls] == [2027] and code == 0 and doc['ok']
    assert line.endswith('; 0 years missing; 2027 not posted yet')
    year = state['years']['2027']
    assert 'error' not in year and year['not_posted_at']
    assert datetime.fromisoformat(year['retry_after']) == JAN + F.NOT_POSTED_RETRY


def test_farm_the_real_workbook_afterwards_is_read(tmp_path):
    host = farm_held(tmp_path)
    host.books[2027] = placeholder()
    farm_run(tmp_path, host, JAN)
    host.books[2027] = workbook([row(seq='1500001')])
    code, doc, state, _ = farm_run(tmp_path, host, JAN + timedelta(days=1, hours=1))
    year = state['years']['2027']
    assert code == 0 and year['complete'] and 'not_posted_at' not in year and 'worksheets_found' not in year
    assert '1500001' in state['candidates'] and len(doc['records']) == 2


@pytest.mark.parametrize('answer', NOT_PLACEHOLDERS, ids=NOT_PLACEHOLDER_IDS)
def test_farm_a_workbook_with_none_of_the_centers_worksheets_that_is_no_placeholder_is_a_fault(tmp_path, capsys,
                                                                                            answer):
    host = farm_held(tmp_path)
    host.books[2027] = answer()
    code, doc, state, line = farm_run(tmp_path, host, JAN, capsys)
    year = state['years']['2027']
    assert code == 1 and year['error'] == SAVED_ERROR and year['worksheets_found'] == 0 and 'not_posted_at' not in year
    assert datetime.fromisoformat(year['retry_after']) == JAN + N.FAILED_RETRY
    assert not doc['ok'] and doc['meta']['missing_years'] == [2027] and line.endswith('s; 1 years missing')


def test_farm_a_fault_after_not_posted_counts_as_missing_and_a_placeholder_after_it_is_not_posted(tmp_path, capsys):
    host = farm_held(tmp_path)
    host.books[2027] = placeholder()
    farm_run(tmp_path, host, JAN)
    host.books[2027] = some_sheets(row(seq='1500001'))
    code, doc, state, line = farm_run(tmp_path, host, JAN + timedelta(days=1, hours=1), capsys)
    assert code == 1 and state['years']['2027']['error'] == SAVED_ERROR
    assert doc['meta']['missing_years'] == [2027] and line.endswith('s; 1 years missing')
    host.books[2027] = placeholder()
    code, doc, state, line = farm_run(tmp_path, host, JAN + timedelta(days=8, hours=2), capsys)
    assert code == 0 and 'error' not in state['years']['2027'] and doc['ok'] and doc['meta']['missing_years'] == []
    assert line.endswith('s; 0 years missing; 2027 not posted yet')


def test_farm_never_takes_a_placeholder_from_the_sewage_readers_state(tmp_path, kept):
    """The sewage reader records no copy for a placeholder, so the farm reader has none to take."""
    out, state = held(tmp_path, {})
    N.run(['--since-year', '2026'], fetch=Center({2027: placeholder()}), now=JAN, out_path=out, state_path=state,
          sleep=lambda s: None)
    sewage = json.loads(state.read_text())['years']['2027']
    assert kept == [] and F.sewage_copy(2027, sewage, {}, tmp_path / 'raw') is None
