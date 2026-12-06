"""The Ohio operator SSO reader's standing gaps (ingest/standing_gaps.py). Refresh 46313967645 (2026-11-29):
"3123 records, 80 errors" and exit 1 on every hourly run. A local run on 2026-11-29 found the causes: Orrville's index
and its listed report, and Wooster's archive index and its three archived reports, answer a browser check page ("One
moment, please... Please wait while your request is being verified", a script that reloads the page): bot detection,
which was read as an index with no links, a non-PDF response and a "changed scan"; Cincinnati's quarterly reports
whose notification tables are scans; Wooster's 2024 and 2025 reports whose tables are blank (as the catalog notes);
Cleveland Heights' 2019-2021 annual matrices. Known gaps now stand; a new one still fails the run."""
import hashlib
import json
from datetime import datetime, timedelta

import pytest

from ingest import oh_sso_annual as S
from test_oh_sso_budget import EPA_LINES, OP, Resp, Site, text_pdf

NOW = '2026-11-29T06:00:00Z'
BOT_PAGE = (b'<!DOCTYPE html><html lang="en"><head><meta charset="utf8"><title>One moment, please...</title>'
            b'<script>(function(){ setTimeout(function(){ window.location.reload(); }, 5000); }())</script></head>'
            b'<body><div>Loader</div><p>Please wait while your request is being verified...</p></body></html>')
WEB_PAGE = b'<!DOCTYPE html><html><head><title>Utilities</title></head><body><p>Our reports</p></body></html>'


def at(hours):
    return (datetime.fromisoformat(NOW.replace('Z', '+00:00')) + timedelta(hours=hours)).isoformat().replace('+00:00', 'Z')


@pytest.fixture(autouse=True)
def _no_raw_saves(monkeypatch):
    monkeypatch.setattr(S, 'save_raw', lambda *a, **k: None)


def run_at(catalog, tmp_path, site, hours):
    out = tmp_path / 'events.json'
    code = S.run(catalog, tmp_path / 'state.json', out, at(hours), site, pause=False)
    return code, json.loads(out.read_text())


def test_a_browser_check_where_a_report_is_listed_is_a_source_side_barrier():
    doc = {'url': 'https://example.org/report.pdf', 'operator': OP, 'format': 'epa4238'}
    with pytest.raises(ValueError, match='browser check'):
        S.parse_document(BOT_PAGE, doc, NOW)
    with pytest.raises(ValueError, match='web page, not a PDF'):
        S.parse_document(WEB_PAGE, doc, NOW)
    # a reviewed (hash-bound) scan whose address now answers a web page is not "a changed scan"
    reviewed = dict(doc, format='reviewed', sha256='0' * 64, observations=[])
    with pytest.raises(ValueError, match='browser check'):
        S.parse_document(BOT_PAGE, reviewed, NOW)
    assert S.gap_cause('ValueError: SSO report address answers a browser check (bot detection), not the report') \
        == 'bot-check'
    assert S.gap_cause('ValueError: SSO report address serves a web page, not a PDF') == 'html-not-pdf'
    assert S.gap_cause('HTTPError: HTTP 404 at example.org') == 'http-404'
    assert S.gap_cause('ValueError: Operator report index answered with a browser check') == 'bot-check'
    assert S.gap_cause('ValueError: SSO scanned document changed; reviewed table must be updated') == 'reviewed-changed'
    assert S.gap_cause('ValueError: Cincinnati notification tables are absent or image-only; review required') \
        == 'table-absent'


def test_an_index_that_answers_a_browser_check_is_named_so(tmp_path):
    class Bot:
        def get(self, url, **kw):
            return Resp(BOT_PAGE)
    catalog = {'operators': [dict(OP, indexes=[{'url': 'https://example.org/sso/', 'match': r'SSO.*Report'}],
                                  documents=[])]}
    _, meta = S.collect_documents(catalog, tmp_path / 'idx.json', NOW, Bot(), pause=False)
    assert meta['errors'] == {'https://example.org/sso/': 'ValueError: Operator report index answered with a browser '
                                                          'check'}


def test_a_bot_checked_report_fails_once_then_stands_and_a_new_unread_report_fails_again(tmp_path):
    good, bot = 'https://example.org/2025.pdf', 'https://example.org/2024.pdf'
    site = Site({good: (text_pdf(EPA_LINES), None, None), bot: (BOT_PAGE, None, None)})
    catalog = {'operators': [dict(OP, documents=[{'url': good, 'format': 'epa4238', 'report_period': '2025'},
                                                 {'url': bot, 'format': 'epa4238', 'report_period': '2024'}])]}
    code, d = run_at(catalog, tmp_path, site, 0)
    assert code == 1 and d['ok'] is False and d['count'] == 2
    code, d = run_at(catalog, tmp_path, site, 1)
    assert code == 0 and d['ok'] is True and d['count'] == 2 and d['error'] is None
    (b,) = d['meta']['barriers']
    assert b['barrier'] == 'browser check (bot detection)' and b['documents'] == 1
    assert b['items'][0]['url'] == bot and b['items'][0]['first_seen'] == at(0)
    assert d['meta']['errors'] == {'example.org/2024.pdf': 'ValueError: SSO report address answers a browser check '
                                                           '(bot detection), not the report'}
    # a third document that cannot be read with a reader-side cause: new, the run fails; three runs and it stands
    odd = 'https://example.org/2023.pdf'
    site.docs[odd] = (text_pdf(['A scanned cover page']), None, None)
    catalog['operators'][0]['documents'].append({'url': odd, 'format': 'epa4238', 'report_period': '2023'})
    codes = [run_at(catalog, tmp_path, site, h)[0] for h in (2, 3, 4)]
    assert codes == [1, 1, 0]
    code, d = run_at(catalog, tmp_path, site, 5)
    assert code == 0 and d['ok'] is False          # a reader-side standing gap leaves health false
    assert d['meta']['gap_ledger'][odd]['cause'] == 'table-absent' and d['meta']['gap_ledger'][odd]['runs'] == 4


def test_a_catalog_document_whose_note_records_a_blank_table_stands_from_the_first_run(tmp_path):
    blank = 'https://example.org/2024.pdf'
    site = Site({blank: (text_pdf(['A scanned cover page']), None, None)})
    catalog = {'operators': [dict(OP, documents=[{'url': blank, 'format': 'epa4238', 'report_period': '2024',
                                                  'note': 'Outfall identification or blank event table only; no '
                                                          'annual zero claim.'}])]}
    code, d = run_at(catalog, tmp_path, site, 0)
    assert code == 0 and d['meta']['gap_ledger'][blank]['cause'] == 'table-absent'


def test_superseded_cumulative_editions_are_listed_but_do_not_fail_the_run(tmp_path):
    good = 'https://example.org/2025.pdf'
    site = Site({good: (text_pdf(EPA_LINES), None, None)})
    catalog = {'operators': [dict(OP, coverage_note='An operator note.',
                                  documents=[{'url': good, 'format': 'epa4238', 'report_period': '2025'},
                                             {'url': 'https://example.org/old.pdf', 'read': False,
                                              'note': 'Earlier cumulative table; the latest is read instead.'}])]}
    code, d = run_at(catalog, tmp_path, site, 0)
    assert code == 0 and d['ok'] is True and len(d['meta']['coverage_gaps']) == 2 and d['meta']['barriers'] == []


def test_the_run_budget_and_lost_rows_still_fail_the_run(tmp_path, monkeypatch):
    good = 'https://example.org/2025.pdf'
    site = Site({good: (text_pdf(EPA_LINES), None, None)})
    catalog = {'operators': [dict(OP, documents=[{'url': good, 'format': 'epa4238', 'report_period': '2025'}])]}
    out = tmp_path / 'events.json'
    assert S.run(catalog, tmp_path / 'state.json', out, NOW, site, pause=False, budget=0) == 1   # still to read


def test_errors_listed_by_the_run_before_the_ledger_count_as_one_earlier_run(tmp_path):
    bot = 'https://example.org/2024.pdf'
    site = Site({bot: (BOT_PAGE, None, None)})
    catalog = {'operators': [dict(OP, documents=[{'url': bot, 'format': 'epa4238', 'report_period': '2024'}])]}
    run_at(catalog, tmp_path, site, 0)
    out = tmp_path / 'events.json'
    d = json.loads(out.read_text())
    d['meta'].pop('gap_ledger')                     # an events file written before the ledger
    out.write_text(json.dumps(d))
    code, d = run_at(catalog, tmp_path, site, 1)
    assert code == 0 and d['meta']['gap_ledger'][bot]['first_seen'] == d['meta']['gap_ledger'][bot]['first_seen']
    assert d['meta']['gap_ledger'][bot]['runs'] == 2
