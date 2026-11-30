"""The shared standing-gap ledger (ingest/standing_gaps.py): a known gap stops failing the hourly run, a new one or a
changed cause still fails it, and every gap stays listed in meta.barriers."""
from ingest import standing_gaps as G

T1, T2, T3, T4 = '2026-11-29T20:00:00Z', '2026-11-29T21:00:00Z', '2026-11-29T22:00:00Z', '2026-11-29T23:00:00Z'
SCAN = {'key': 'https://example.gov/a.pdf', 'url': 'https://example.gov/a.pdf', 'cause': 'no-text-layer',
        'barrier': 'scanned image, no text layer', 'source_side': True}
ROW = {'key': 'PA-70-2026', 'url': 'https://example.gov/list', 'cause': 'unread-wording',
       'barrier': 'wording we do not read yet', 'unit': 'row', 'label': 'PA-70-2026'}


def run(prev_meta, gaps, now, **kw):
    v = G.reconcile(prev_meta, gaps, now, **kw)
    return v, G.meta_fields(v)


def test_no_gaps_exits_zero_and_is_healthy():
    v, meta = run({}, [], T1)
    assert v.exit_code == 0 and v.health_ok and meta['barriers'] == [] and meta['gap_ledger'] == {}


def test_a_new_source_side_gap_fails_once_then_stands():
    v1, m1 = run({}, [SCAN], T1)
    assert v1.exit_code == 1 and v1.new == [SCAN['key']] and not v1.health_ok
    v2, m2 = run(m1, [SCAN], T2)
    assert v2.exit_code == 0 and v2.standing == [SCAN['key']] and v2.health_ok
    assert m2['gap_ledger'][SCAN['key']]['first_seen'] == T1 and m2['gap_ledger'][SCAN['key']]['runs'] == 2


def test_a_readers_own_gap_stands_after_three_consecutive_runs_and_leaves_health_to_the_reader():
    v1, m1 = run({}, [ROW], T1)
    v2, m2 = run(m1, [ROW], T2)
    assert (v1.exit_code, v2.exit_code) == (1, 1) and v2.unconfirmed == [ROW['key']]
    v3, m3 = run(m2, [ROW], T3)
    assert v3.exit_code == 0 and v3.standing == [ROW['key']]
    assert not v3.health_ok          # standing, but the reader's own: not a complete read
    assert m3['gap_ledger'][ROW['key']]['runs'] == 3


def test_a_changed_cause_is_new_again():
    _, m1 = run({}, [SCAN], T1)
    _, m2 = run(m1, [SCAN], T2)
    v3, m3 = run(m2, [dict(SCAN, cause='http-404', barrier='address answers 404')], T3)
    assert v3.exit_code == 1 and v3.changed == [SCAN['key']] and v3.new == [SCAN['key']]
    assert m3['gap_ledger'][SCAN['key']] == {'url': SCAN['url'], 'cause': 'http-404', 'barrier': 'address answers 404',
                                             'source_side': True, 'first_seen': T3, 'last_seen': T3, 'runs': 1}
    assert '(a new cause)' in v3.problems()[0]


def test_a_new_gap_beside_standing_ones_fails_the_run_and_a_gap_read_again_leaves_the_ledger():
    _, m1 = run({}, [SCAN], T1)
    _, m2 = run(m1, [SCAN], T2)
    v3, m3 = run(m2, [SCAN, ROW], T3)
    assert v3.exit_code == 1 and v3.new == [ROW['key']] and v3.standing == [SCAN['key']]
    v4, m4 = run(m3, [ROW], T4)
    assert SCAN['key'] not in m4['gap_ledger'] and m4['gap_ledger'][ROW['key']]['runs'] == 2


def test_a_run_interrupted_by_a_read_restarts_the_count():
    _, m1 = run({}, [ROW], T1)
    _, m2 = run(m1, [], T2)          # read in this run
    v3, _ = run(m2, [ROW], T3)
    assert v3.new == [ROW['key']] and v3.exit_code == 1


def test_a_gap_recorded_in_a_reviewed_reference_file_stands_from_the_first_run():
    v, m = run({}, [dict(SCAN, recorded=True)], T1)
    assert v.exit_code == 0 and v.health_ok and v.new == [] and v.standing == [SCAN['key']]


def test_legacy_listing_counts_as_the_previous_run():
    v, m = run({'unread': {'x': 1}}, [ROW], T2, legacy={ROW['key']: 'unread-wording'}, legacy_seen=T1)
    assert v.new == [] and v.exit_code == 1 and m['gap_ledger'][ROW['key']] == {
        'url': ROW['url'], 'cause': 'unread-wording', 'barrier': 'wording we do not read yet', 'source_side': False,
        'first_seen': T1, 'last_seen': T2, 'runs': 2}
    v2, _ = run({}, [SCAN], T2, legacy={SCAN['key']: 'no-text-layer'}, legacy_seen=T1)
    assert v2.exit_code == 0       # listed before, confirmed at the source
    v3, _ = run({}, [SCAN], T2, legacy={SCAN['key']: 'parse-failed'}, legacy_seen=T1)
    assert v3.exit_code == 1 and v3.new == [SCAN['key']]


def test_barriers_list_every_gap_with_its_address_reason_and_first_sighting():
    _, m1 = run({}, [SCAN], T1)
    v, m = run(m1, [SCAN, dict(ROW, reason='a proclamation in a new wording')], T2)
    scan, row = m['barriers']
    assert scan == {'barrier': 'scanned image, no text layer', 'documents': 1,
                    'items': [{'url': SCAN['url'], 'first_seen': T1, 'standing': True}], 'first_seen': T1,
                    'note': '1 document listed by this source could not be read (scanned image, no text layer). '
                            'We list each with its address and when we first saw it.'}
    assert 'documents' not in row and row['items'] == [{'url': ROW['url'], 'label': 'PA-70-2026',
                                                        'reason': 'a proclamation in a new wording', 'first_seen': T2,
                                                        'standing': False}]
    assert row['note'].startswith('1 table row listed by this source')
    assert m['standing_gaps'] == 1 and m['new_gaps'] == 1


def test_existing_barriers_come_first_and_notes_can_be_worded_by_the_reader():
    v = G.reconcile({}, [SCAN], T1)
    out = G.meta_fields(v, {'scanned image, no text layer': lambda n: f'{n} notice is a scan.'},
                        existing_barriers=[{'barrier': 'x'}])
    assert out['barriers'][0] == {'barrier': 'x'} and out['barriers'][1]['note'] == '1 notice is a scan.'


def test_the_ledger_is_not_public_feed_meta():
    from export.build import PUBLIC_FEED_META
    assert G.LEDGER not in PUBLIC_FEED_META and 'barriers' in PUBLIC_FEED_META
