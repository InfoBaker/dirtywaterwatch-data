"""Maine DEP CSO status report: rows whose text drops empty cells are read year by year from the PDF's cell
positions (tests/fixtures/me_dep_cso/report_cells.json, Rockland and Randolph from the 2024 and 2025 reports)."""
import hashlib
import json
from pathlib import Path

import pytest

from ingest import me_dep_cso as M

FIX = Path(__file__).parent / 'fixtures' / 'me_dep_cso' / 'report_cells.json'
ROCKLAND, RANDOLPH = 'ME0100595', 'ME0102423'
FLOW, EVENTS = 'Maine CSO Permittee Flow Data', 'Maine CSO Permittee Annual Number of CSO Discharge Events'


def cells():
    return json.loads(FIX.read_text())


def by_year(report, table, permit):
    row = cells()['reports'][report]['tables'][table]['rows'][permit]
    return M.cells_by_year(row['header'], row['cells'])


def report_text(tmp_path, flow, events, monkeypatch=None):
    """A report text of these rows; with monkeypatch, the text BLANK_CELLS was checked against."""
    path = tmp_path / 'report.txt'
    path.write_text('\n'.join([FLOW, *flow, EVENTS, *events, 'Total Number of CSO Discharge Events 1', '']))
    if monkeypatch:
        monkeypatch.setitem(M.BLANK_CELLS_TEXT, 2025, hashlib.sha256(path.read_bytes()).hexdigest())
    return {'year': 2025, 'text': path}


@pytest.mark.parametrize('table', ['flow', 'events'])
def test_positions_show_rocklands_empty_cells_and_place_every_figure(table):
    rock = by_year('2025', table, ROCKLAND)
    assert {y for y, v in rock.items() if v is None} == set(M.BLANK_CELLS[(2025, table, ROCKLAND)])
    assert [rock[y] for y in range(2016, 2026)] == ['0'] * 10
    assert rock[1987] == rock[1988] == ('47,000,000' if table == 'flow' else '23')
    # a full row: every column filled, in the text's order
    header, randolph, rockland = cells()['text_rows']['2025'][table]
    full = by_year('2025', table, RANDOLPH)
    assert None not in full.values()
    assert list(full.values()) == randolph.split()[2:]
    assert [v for v in rock.values() if v is not None] == rockland.split()[2:]
    assert list(full) == [int(y) for y in header.split()[4:]]


def test_2024_report_cells_give_rocklands_first_published_2024_figures():
    flow, events = by_year('2024', 'flow', ROCKLAND), by_year('2024', 'events', ROCKLAND)
    assert {y for y, v in flow.items() if v is None} == {2010, 2011, 2012, 2013, 2014, 2015}
    assert {y for y, v in events.items() if v is None} == {2010, 2011, 2012, 2013, 2014, 2015}
    assert (int(flow[2024]), int(events[2024])) == M.TRANSCRIBED_2024[ROCKLAND] == (0, 0)
    assert by_year('2024', 'flow', RANDOLPH)[2024] == '50,000'


def test_cells_outside_or_sharing_a_column_are_errors():
    row = cells()['reports']['2025']['tables']['flow']['rows'][ROCKLAND]
    with pytest.raises(ValueError, match='two cells'):
        M.cells_by_year(row['header'], row['cells'] + [[row['cells'][-1][0] - 1, '5']])
    with pytest.raises(ValueError, match='outside'):
        M.cells_by_year(row['header'], [[100.0, '5']])
    with pytest.raises(ValueError, match='outside'):
        M.cells_by_year(row['header'], [[row['header'][-1][0] + 200, '5']])


def test_load_report_reads_rockland_year_by_year(tmp_path, monkeypatch):
    rows = cells()['text_rows']['2025']
    out = M.load_report(report_text(tmp_path, rows['flow'], rows['events'], monkeypatch))
    rock = out['rows'][ROCKLAND]
    assert rock['gal'] == {1987: 47_000_000, 1988: 47_000_000, **{y: None for y in range(2011, 2016)},
                           **{y: 0 for y in range(2016, 2026)}}
    assert rock['days'] == {1987: 23, 1988: 23, **{y: None for y in range(2011, 2016)}, **{y: 0 for y in range(2016, 2026)}}
    assert out['rows'][RANDOLPH]['gal'][2024] == 50_000 and out['rows'][RANDOLPH]['days'][2024] == 2


def test_values_are_never_shifted_between_columns(tmp_path, monkeypatch):
    years = list(range(2011, 2016))
    assert M.year_values(years, [1, 2, 3], blank=(2011, 2012)) == {2011: None, 2012: None, 2013: 1, 2014: 2, 2015: 3}
    assert M.year_values(years, [1, 2], blank=(2011, 2012)) is None          # one value missing elsewhere
    assert M.year_values(years, [1, 2, 3, 4], blank=(2011, 2012)) is None    # a filled cell the PDF showed empty
    assert M.year_values(years, [1, 2, 3], blank=(2009, 2010)) is None       # empty columns not in this table
    assert M.year_values(years, [1, 2, 3]) is None
    assert M.year_values(years, [1, 2, 3, 4, 5], blank=(2011,)) == dict(zip(years, [1, 2, 3, 4, 5]))
    rows = cells()['text_rows']['2025']
    short = [*rows['flow'][:2], rows['flow'][2].rsplit(' ', 1)[0]]       # Rockland with one 0 fewer
    assert M.load_report(report_text(tmp_path, short, rows['events'], monkeypatch))['rows'][ROCKLAND]['gal'] is None


def test_a_report_text_not_checked_by_position_places_no_blank_row(tmp_path):
    """The same rows in a text BLANK_CELLS was not checked against (extracted again, or a revised report whose empty
    cells may sit elsewhere with the same count): Rockland is not placed; full rows still are."""
    rows = cells()['text_rows']['2025']
    out = M.load_report(report_text(tmp_path, rows['flow'], rows['events']))
    assert out['rows'][ROCKLAND]['gal'] is None and out['rows'][ROCKLAND]['days'] is None
    assert out['rows'][RANDOLPH]['gal'][2024] == 50_000


def test_the_tracked_report_text_is_the_one_checked_by_position():
    rep = next(r for r in M.REPORTS if r['year'] == 2025)
    assert hashlib.sha256(rep['text'].read_bytes()).hexdigest() == M.BLANK_CELLS_TEXT[2025]


def test_run_records_rockland_by_year_with_no_problems(tmp_path, monkeypatch):
    written = {}
    monkeypatch.setattr(M, 'fetch_layer', lambda: ([], 'test', None))
    monkeypatch.setattr(M, 'BUILD_DIR', tmp_path)
    monkeypatch.setattr(M, 'write_events', lambda sid, records, **kw: written.update(records=records, **kw) or tmp_path)
    assert all(r['text'].exists() for r in M.REPORTS)
    assert M.main([]) == 0
    assert written['ok'] and written['meta']['problems'] == []
    rock = {r['source_record_id']: r for r in written['records'] if r['npdes_permit'] == ROCKLAND}
    assert sorted(rock) == [f'{ROCKLAND}:{y}' for y in range(2011, 2026)]
    for y in range(2011, 2016):
        r = rock[f'{ROCKLAND}:{y}']
        assert r['volume_gal'] is None and r['raw']['event_days'] is None and r['parse_error'] is None
        assert r['raw']['note'] == f"The report's {y} cell is blank in its flow and event tables."
        assert r['volume_text'] == 'not reported in the report table'
    for y in (*range(2016, 2024), 2025):
        r = rock[f'{ROCKLAND}:{y}']
        assert r['volume_gal'] == 0 and r['raw']['event_days'] == 0 and r['raw']['report_year'] == 2025
    first = rock[f'{ROCKLAND}:2024']
    assert first['volume_gal'] == 0 and first['raw']['event_days'] == 0 and first['raw']['report_year'] == 2024
    assert first['raw']['confirmed_in'] == M.REPORTS[0]['title'] and first['parse_error'] is None
    assert first['raw']['note'].endswith('2024 column read by cell position from the report PDF')
