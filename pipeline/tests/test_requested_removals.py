"""Decision 57: source text passes; only explicit requests remove public records."""
import json
import pytest
import common
from export import detail

TEXT = 'Inspector Jane Example at 123 Sample Road; jane@example.org; (212) 555-0123'


def test_public_record_helpers_preserve_source_text():
    for fn in (common.scrub_text, common.scrub_names, common.scrub_residence_numbers,
               common.strip_house_numbers, detail._clean):
        assert fn(TEXT) == TEXT
    assert common.drop_house_numbers(TEXT, [('123', 'Sample')]) == TEXT
    obj = {'contact': TEXT, 'nested': [{'reporter': TEXT}]}
    assert common.strip_personal(obj) == obj
    assert common.scrub_discharger({'discharger_name': 'Jane Example'}) == {'discharger_name': 'Jane Example'}


def test_default_redaction_never_reads_the_old_blocklist(monkeypatch):
    from build import redact
    monkeypatch.setattr(redact, 'blocklist', lambda *a: pytest.fail('legacy list read'))
    row = {'event_id': 'a:1', 'source_id': 'a', 'advice_text': TEXT, 'raw': {'contact': TEXT}}
    assert redact.redact_events([row]) == [row]


def entry(kind='text', match='Sample', scope=None, **kw):
    return {'id': 'request-001', 'added': '2026-11-25', 'kind': kind, 'match': match,
            'scope': scope or {}, **kw}


def policy(*entries):
    from export.removals import RemovalList
    return RemovalList(list(entries))


def test_absent_list(tmp_path):
    from export.removals import RemovalList
    p = RemovalList.load(tmp_path / 'absent.json')
    assert p.apply({'text': TEXT}) == {'text': TEXT}
    assert p.enforce(tmp_path) == 0


@pytest.mark.parametrize('scope', [{}, {'source_id': 'a'}, {'event_id': 'a:1'},
                                    {'source_id': 'a', 'event_id': 'a:1'}])
def test_text_request_scope_and_case(scope):
    p = policy(entry(scope=scope))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'note': 'SAMPLE Road'}, 'advice_text': 'Sample Road'}
    out = p.apply(row)
    assert out['raw']['note'] == '[removed on request] Road'
    assert row['raw']['note'] == 'SAMPLE Road'
    if scope:
        other = {**row, 'source_id': 'b', 'event_id': 'b:1'}
        assert p.apply(other) == other


def test_field_request_and_copy_propagation():
    p = policy(entry('field', 'raw.contact', {'event_id': 'a:1'}))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'contact': TEXT}, 'advice_text': TEXT}
    p.register([row])
    out = p.apply(row)
    assert 'contact' not in out['raw']
    assert TEXT not in json.dumps(out)
    assert TEXT not in json.dumps(p.apply({'event_id': 'a:1', 'detail': {'notes': TEXT}}))


def test_record_request_history_and_references():
    p = policy(entry('record', 'a:1', {'source_id': 'a'}))
    p.register([{'event_id': 'a:1', 'source_id': 'a', 'advice_text': TEXT}])
    assert p.apply({'events': [{'event_id': 'a:1'}, {'event_id': 'b:1'}]}) == {'events': [{'event_id': 'b:1'}]}
    assert p.apply({'intervals': {'water': [['start', 'end', 'red', 'rule', 'a:1']]}}) == {'intervals': {'water': []}}


def test_all_payloads_csv_and_postcheck_remove_remaining_record(tmp_path, capsys):
    p = policy(entry(scope={'event_id': 'a:1'}))
    p.register([{'event_id': 'a:1', 'source_id': 'a'}])
    (tmp_path / 'events.json').write_text(json.dumps({'events': [
        {'event_id': 'a:1', 'note': 'Sample'}, {'event_id': 'b:1', 'note': 'Sample'}]}))
    (tmp_path / 'download.csv').write_text('event_id,source_id,note\na:1,a,Sample\nb:1,b,Sample\n')
    p.publish(tmp_path)
    assert '[removed on request]' in (tmp_path / 'download.csv').read_text()
    (tmp_path / 'extra.json').write_text(json.dumps({'events': [{'event_id': 'a:1', 'note': 'Sample'}]}))
    assert p.enforce(tmp_path) > 0
    assert json.loads((tmp_path / 'extra.json').read_text())['events'] == []
    assert 'a:1' not in (tmp_path / 'download.csv').read_text()
    assert 'b:1' in (tmp_path / 'download.csv').read_text()
    log = capsys.readouterr().out
    assert 'extra.json' in log and 'request-001' in log and 'Sample' not in log


def test_secret_masking_still_runs():
    assert 'TEST_TOKEN_VALUE' not in common.redact_secrets('token=TEST_TOKEN_VALUE')


@pytest.mark.parametrize('module,name', [
    ('ct_deep', 'scrub'), ('ma_massdep', 'scrub'), ('mountain_scrub', 'scrub'),
    ('ia_id_privacy', 'scrub'), ('fl_dep_pnp', 'scrub'), ('fl_dep_pnp', 'scrub_name_field'),
    ('mi_egle_mienviro', 'party_name'), ('mi_egle_mienviro', 'free_text'),
    ('de_dnrec_derns', 'scrub'), ('sc_florence_sso', 'scrub_text'),
    ('md_mde_overflows', 'scrub_people'), ('mo_kc_water_news', 'safe_text'),
    ('oh_neorsd_cso', 'scrub_location'), ('tx_spill_notice_form', 'street_place'),
    ('va_deq_prep', 'scrub_free'), ('wv_dep_hab_advisories', 'scrub_advisory'),
    ('wy_deq_spills', 'scrub_free'), ('il_idph_beachguard', 'scrub_comment'),
    ('ca_swrcb_ciwqs_spills', 'location_name'), ('ca_swrcb_ciwqs_spills', 'entity_name'),
    ('wi_mmsd_storm_updates', 'scrub_names'), ('generic.fieldmap', 'scrub_strict_names'),
])
def test_source_helpers_keep_published_text(module, name):
    import importlib
    fn = getattr(importlib.import_module('ingest.' + module), name)
    obj = {'contact': TEXT} if module in ('ct_deep', 'ma_massdep') else TEXT
    assert fn(obj) == obj


def test_source_coordinates_are_kept_exactly():
    from ingest import ca_swrcb_ciwqs_spills as ca, ca_swrcb_ciwqs_sso_2006 as old
    from ingest import tx_houston_sso_monthly as tx
    a = {'lat': '34.123456', 'lon': '-118.123456', 'appearance_points': 'Lateral Clean Out (Private)'}
    assert ca.scrubbed_row(a)['lat'] == a['lat']
    assert old.scrubbed_row(a)['lat'] == a['lat']
    feature = {'attributes': {'EXCURSIONID': 1, 'ADDRESS': TEXT}, 'geometry': {'x': -95.123456, 'y': 29.123456}}
    assert tx.safe_history_feature(feature)['geometry'] == feature['geometry']


def test_invalid_list_fails_without_echoing_contents(tmp_path):
    from export.removals import RemovalList
    path = tmp_path / 'requests.json'
    path.write_text('[{"match": "PRIVATE_REQUEST_CONTENT"}]')
    with pytest.raises(ValueError) as err:
        RemovalList.load(path)
    assert 'PRIVATE_REQUEST_CONTENT' not in str(err.value)


def test_text_replacement_is_literal_and_case_sensitive_opt_in():
    p = policy(entry(match='a.b', replacement='\\1', case_sensitive=True))
    assert p.apply({'note': 'a.b A.B axb'}) == {'note': '\\1 A.B axb'}


def test_every_payload_and_history_only_rows(tmp_path):
    p = policy(entry(match='public phrase'))
    for name in ['waters.json', 'dischargers.json', 'outfalls.json', 'feed.xml', 'extra.txt']:
        path = tmp_path / name
        path.write_text(json.dumps({'note': 'PUBLIC PHRASE'}) if name.endswith('.json') else '<p>PUBLIC PHRASE</p>')
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    assert all('public phrase' not in x.read_text().lower() for x in tmp_path.iterdir())


def test_cli_ids_only_and_private_fetch(tmp_path, monkeypatch, capsys):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('removal_cli', Path(__file__).resolve().parents[2] / 'scripts/removal_list.py')
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    remote = [entry(match='PRIVATE_REQUEST_CONTENT')]
    def transfer(action, path):
        if action == 'get':
            path.write_text(json.dumps(remote))
        else:
            remote[:] = json.loads(path.read_text())
        return True
    monkeypatch.setattr(cli, 'transfer', transfer)
    assert cli.main(['list']) == 0
    assert capsys.readouterr().out == 'request-001\n'
    assert cli.main(['remove', 'request-001']) == 0 and remote == []
    added = tmp_path / 'entry.json'
    added.write_text(json.dumps(entry(match='PRIVATE_REQUEST_CONTENT')))
    assert cli.main(['add', '--file', str(added)]) == 0
    assert capsys.readouterr().out == ''
    dest = tmp_path / 'private' / 'requests.json'
    cli.fetch(dest)
    assert dest.stat().st_mode & 0o777 == 0o600
    monkeypatch.setattr(cli, 'transfer', lambda *a: False)
    cli.fetch(dest)
    assert json.loads(dest.read_text()) == []


def test_history_record_removal_without_current_source_record():
    p = policy(entry('record', 'archived:9', {'source_id': 'archived'}))
    assert p.apply({'intervals': {'water': [['start', 'end', 'red', 'rule', 'archived:9']]}}) == {'intervals': {'water': []}}
    assert p.apply({'event_id': 'other:1', 'note': 'Sample'})['note'] == 'Sample'


def test_postcheck_nested_hit_removes_event_not_just_raw(tmp_path, capsys):
    p = policy(entry())
    path = tmp_path / 'event.json'
    path.write_text(json.dumps({'event_id': 'a:1', 'raw': {'notes': 'Sample'}}))
    assert p.enforce(tmp_path) == 1
    assert path.read_text().strip() in ('', 'null')
    assert 'Sample' not in capsys.readouterr().out


def test_csv_requested_field_is_removed_from_header_too(tmp_path):
    p = policy(entry('field', 'contact'))
    path = tmp_path / 'rows.csv'
    path.write_text('event_id,contact,note\na:1,Sample,public\n')
    p.register([{'event_id': 'a:1', 'contact': 'Sample'}])
    p.publish(tmp_path)
    assert path.read_text().splitlines() == ['event_id,note', 'a:1,public']
    assert p.enforce(tmp_path) == 0


def test_record_request_removes_identified_unstructured_payload(tmp_path):
    p = policy(entry('record', 'a:1'))
    path = tmp_path / 'feed.xml'
    path.write_text('<feed><entry><id>a:1</id>Sample</entry></feed>')
    p.publish(tmp_path)
    assert path.read_text().strip() in ('', 'null')


def test_scoped_field_case_sensitive_path():
    p = policy(entry('field', 'raw.Contact', case_sensitive=True))
    assert p.apply({'raw': {'contact': 'kept'}}) == {'raw': {'contact': 'kept'}}


def test_record_removal_keeps_unrelated_id_references():
    p = policy(entry('record', 'a:1'))
    assert p.apply({'events': ['a:1', 'b:1']}) == {'events': ['b:1']}


def test_montana_saved_advisory_keeps_full_source_narrative():
    from ingest import mt_deq_hab_map as mt
    row = {'advisory_issued': '11/1/2026 HAB warning: ' + TEXT,
           'advisory_lifted': 'lifted 11/12/2026 by ' + TEXT}
    got = mt.safe_rows({'features': [{'attributes': row, 'geometry': {'x': -111.123456, 'y': 46.123456}}]})
    assert got['features'][0]['attributes'] == row


def test_arkansas_published_beach_label_keeps_added_text():
    from ingest import ar_adh_swim_beaches as ar
    assert ar.read(['SB901 - Example Beach - ' + TEXT])['SB901'] == 'Example Beach - ' + TEXT


def test_miami_keeps_source_points_and_utility_name():
    from ingest import fl_miami_dade_sso as miami
    row = {'LAT': 25.123456, 'LON': -80.123456, 'UTILITYNAME': TEXT}
    got = miami.safe_attributes(row)
    assert got['LAT'] == row['LAT'] and got['LON'] == row['LON']
    assert got['UTILITYNAME'] == TEXT


def test_colorado_download_keeps_extra_source_columns():
    from ingest import co_cdphe_toxic_algae as co
    text = ','.join([*co.COLUMNS, 'Contact']) + '\n' + ','.join([''] * len(co.COLUMNS) + [TEXT]) + '\n'
    assert TEXT in co.scrubbed_csv(text)


def test_portland_notice_keeps_source_contact_lines():
    from ingest import or_bes_news as portland
    page = '<main><h1>Title</h1><p>Overflow began today.</p><p>Media Contact</p><p>' + TEXT + '</p></main>'
    assert TEXT in portland.page_lines(page)['lines']


@pytest.mark.parametrize('kind', ['field', 'record'])
@pytest.mark.parametrize('scope', [{}, {'source_id': 'a'}, {'event_id': 'a:1'},
                                    {'source_id': 'a', 'event_id': 'a:1'}])
def test_field_and_record_scope_matrix(kind, scope):
    p = policy(entry(kind, 'note' if kind == 'field' else 'Sample', scope))
    row = {'source_id': 'a', 'event_id': 'a:1', 'note': 'Sample'}
    out = p.apply(row)
    assert out is None if kind == 'record' else 'note' not in out
    if scope:
        other = {**row, 'source_id': 'b', 'event_id': 'b:1'}
        assert p.apply(other) == other


def test_numeric_and_scalar_record_copies_are_checked(tmp_path):
    p = policy(entry('text', '12345'))
    path = tmp_path / 'numeric.json'
    path.write_text('{"event_id":"a:1", "number":12345}')
    p.publish(tmp_path)
    assert '12345' not in path.read_text()
    p = policy(entry('record', 'Sample'))
    path.write_text('{"labels":["Sample","Other"]}')
    p.publish(tmp_path)
    assert json.loads(path.read_text()) == {'labels': ['Sample', 'Other']}
    assert p.enforce(tmp_path) == 0


def test_compact_global_field_removal_drops_column(tmp_path):
    p = policy(entry('field', 'note'))
    path = tmp_path / 'index.json'
    path.write_text(json.dumps({'fields': ['event_id', 'note'], 'rows': [['a:1', 'Sample']]}))
    p.publish(tmp_path)
    assert json.loads(path.read_text()) == {'fields': ['event_id'], 'rows': [['a:1']], 'count': 1}


def test_final_check_sees_entity_encoded_feed_text(tmp_path, capsys):
    p = policy(entry(match='Sample & Other'))
    path = tmp_path / 'feed.xml'
    path.write_text('<feed>Sample &amp; Other</feed>')
    assert p.enforce(tmp_path) == 1
    assert path.read_text() == ''
    assert 'Sample' not in capsys.readouterr().out


def test_notice_parsers_keep_unselected_source_text():
    from pathlib import Path
    from ingest import oh_fremont_cso as fremont, oh_avon_lake_cso as avon
    fixtures = Path(__file__).parent / 'fixtures'
    for module, pattern in [(fremont, 'oh_fremont*texts.json'), (avon, 'oh_avon*texts.json')]:
        files = sorted(fixtures.glob(pattern))
        assert files
        text = next(v for v in json.loads(files[0].read_text()).values() if v)
        assert module.parse(text)['source_text'] == text


def test_removed_geojson_feature_keeps_no_orphan_geometry(tmp_path):
    path = tmp_path / 'map.geojson'
    feature = {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [-80, 30]},
               'properties': {'event_id': 'a:1', 'note': 'Sample'}}
    path.write_text(json.dumps({'type': 'FeatureCollection', 'features': [feature]}))
    p = policy(entry('record', 'a:1'))
    p.publish(tmp_path)
    assert json.loads(path.read_text())['features'] == []
    path.write_text(json.dumps({'type': 'FeatureCollection', 'features': [feature]}))
    p = policy(entry(scope={'event_id': 'a:1'}))
    assert p.enforce(tmp_path) == 1
    assert json.loads(path.read_text())['features'] == []


def test_history_interval_scope_and_postcheck_boundary(tmp_path):
    p = policy(entry(scope={'event_id': 'a:1'}))
    path = tmp_path / 'history.json'
    rows = [['start', 'end', 'red', 'Sample', eid] for eid in ('a:1', 'b:1')]
    path.write_text(json.dumps({'intervals': {'water': rows}}))
    p.publish(tmp_path)
    assert json.loads(path.read_text())['intervals']['water'][1] == rows[1]
    path.write_text(json.dumps({'intervals': {'water': rows}}))
    assert p.enforce(tmp_path) == 1
    assert json.loads(path.read_text())['intervals']['water'] == [rows[1]]


def test_postcheck_record_id_request_rejects_new_standalone_file(tmp_path, capsys):
    p = policy(entry('record', 'a:1'))
    path = tmp_path / 'late.json'
    path.write_text('{"event_id":"a:1","note":"public"}')
    assert p.enforce(tmp_path) == 1
    assert json.loads(path.read_text()) is None
    assert 'request-001' in capsys.readouterr().out


def test_postcheck_drops_every_record_for_repeated_nested_match(tmp_path):
    p = policy(entry())
    path = tmp_path / 'events.json'
    path.write_text(json.dumps({'events': [
        {'event_id': f'a:{i}', 'raw': {'notes': ['Sample']}} for i in (1, 2)]}))
    assert p.enforce(tmp_path) == 1
    assert json.loads(path.read_text()) == {'events': []}


def test_record_identifier_matches_whole_id_not_an_id_prefix():
    p = policy(entry('record', 'a:1'))
    row = {'event_id': 'a:10', 'note': 'public'}
    assert p.apply(row) == row
    assert p.apply({'event_id': 'A:1'}) is None


def test_record_identifier_key_is_not_published(tmp_path):
    p = policy(entry('record', 'a:1'))
    path = tmp_path / 'records.json'
    path.write_text('{"a:1":{"note":"public"},"Other":{"note":"public"}}')
    p.publish(tmp_path)
    assert json.loads(path.read_text()) == {'Other': {'note': 'public'}}


def test_record_removal_updates_its_envelope_count():
    p = policy(entry('record', 'a:1'))
    assert p.apply({'count': 2, 'events': [{'event_id': 'a:1'}, {'event_id': 'a:2'}]}) == {
        'count': 1, 'events': [{'event_id': 'a:2'}]}


def test_postcheck_does_not_log_requested_text_in_filename(tmp_path, capsys):
    p = policy(entry())
    (tmp_path / 'Sample.json').write_text('{"event_id":"a:1","note":"Sample"}')
    p.enforce(tmp_path)
    log = capsys.readouterr().out
    assert 'Sample' not in log
    assert 'request-001' in log and '.json' in log


def test_record_backstop_preserves_other_identifier_in_feed(tmp_path):
    p = policy(entry('record', 'a:1'))
    path = tmp_path / 'feed.xml'
    body = '<feed><entry><id>a:10</id>Sewer overflow ongoing</entry></feed>'
    path.write_text(body)
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    assert path.read_text() == body


def test_a_field_request_removes_a_copied_number(tmp_path):
    p = policy(entry('field', 'raw.contact', {'event_id': 'a:1'}))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'contact': 2025550147}, 'advice_text': 'Call 2025550147'}
    p.register([row])
    out = p.apply(row)
    assert 'contact' not in out['raw'] and '2025550147' not in json.dumps(out)
    (tmp_path / 'events.json').write_text(json.dumps({'events': [row]}))
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    assert '2025550147' not in (tmp_path / 'events.json').read_text()


def test_a_block_is_removed_whole_and_its_copies_by_naming_them(tmp_path):
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'contact': {'Sample Farm LLC': {'phone': 2025550147}}},
           'advice_text': 'Sample Farm LLC, call 2025550147'}
    # The block alone: it goes whole, and nothing inside it is looked for elsewhere.
    p = policy(entry('field', 'raw.contact', {'event_id': 'a:1'}))
    p.register([row])
    out = p.apply(row)
    assert 'contact' not in out['raw'] and out['advice_text'] == row['advice_text']
    # Its copies go by naming them: the field that holds the number, and the name as text.
    p = policy(entry('field', 'raw.contact', {'event_id': 'a:1'}),
               {**entry('field', 'raw.contact.Sample Farm LLC.phone', {'event_id': 'a:1'}), 'id': 'request-002'},
               {**entry('text', 'Sample Farm LLC', {'event_id': 'a:1'}), 'id': 'request-003'})
    p.register([row])
    out = p.apply(row)
    assert 'contact' not in out['raw']
    assert 'Sample Farm LLC' not in json.dumps(out) and '2025550147' not in json.dumps(out)
    (tmp_path / 'events.json').write_text(json.dumps({'events': [row]}))
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    body = (tmp_path / 'events.json').read_text()
    assert 'Sample Farm LLC' not in body and '2025550147' not in body


# A field request that names a block, and the numbers a removed field held.

def farm_record(eid='a:1', sid='a'):
    return {'source_id': sid, 'event_id': eid, 'status': 'open', 'count': 12, 'head_text': '12 head, 2012 survey',
            'title': 'Complaint at Sample Dairy: manure reached the creek yesterday', 'note': 'Notified the county',
            'rules_ref': 'yellow.by_event_type.farm_release.by_animal.cattle',
            'farm': {'record_kind': 'complaint', 'animal': 'cattle', 'water_reached': 'yes', 'fish_kill': True,
                     'head': 12, 'status': 'no', 'facility_as_written': 'Sample Dairy'}}


def without_farm(record):
    return {k: v for k, v in record.items() if k != 'farm'}


def aggregates():
    return {'counts': {'sewage': 2161, 'farm': 1}, 'count': 12, 'n': 2161, 'share': 0.12,
            'rules': {'farm': {'text': 'Thirty days', 'source': 'rule'}},
            'note': 'A complaint is one record kind; context for 2026-12-21', 'flags': [True, False, None]}


@pytest.mark.parametrize('scope', [{}, {'event_id': 'a:1'}, {'source_id': 'a'}, {'source_id': 'a', 'event_id': 'a:1'}])
def test_a_block_request_removes_the_block_and_nothing_else(scope):
    p = policy(entry('field', 'farm', scope))
    other = farm_record('b:2', 'b')
    p.register([farm_record(), other, aggregates()])
    # The block goes whole. Its key names and values are looked for nowhere: the record's other words, its
    # numbers, its rule reference and a key spelled like one inside the block are what they were.
    assert p.apply(farm_record()) == without_farm(farm_record())
    assert p.apply({'event_id': 'a:1', 'detail': 'Sample Dairy, 12 head'}) == {
        'event_id': 'a:1', 'detail': 'Sample Dairy, 12 head'}
    kept = p.apply({'count': 12, 'n': 2161, 'share': 0.12, 'year': 2012, 'flags': [True, False, None]})
    assert kept == {'count': 12, 'n': 2161, 'share': 0.12, 'year': 2012, 'flags': [True, False, None]}
    assert all(type(kept[k]) is type(v) for k, v in {'count': 12, 'n': 2161, 'share': 0.12, 'year': 2012}.items())
    summary = p.apply(aggregates())
    if scope:
        # A request with a scope removes the field from the record it names, never from what names no record.
        assert summary == aggregates()
        assert p.apply(other) == other
    else:
        # Without a scope every key so named goes, in records and in everything else; nothing else changes.
        expected = aggregates()
        del expected['counts']['farm'], expected['rules']['farm']
        assert summary == expected and type(summary['count']) is int and type(summary['n']) is int
        assert p.apply(other) == without_farm(other)


def test_a_copy_of_a_block_s_words_goes_by_naming_the_field_that_holds_them():
    p = policy(entry('field', 'farm', {'event_id': 'a:1'}),
               {**entry('field', 'farm.facility_as_written', {'event_id': 'a:1'}), 'id': 'request-002'})
    other = farm_record('b:2', 'b')
    p.register([farm_record(), other])
    out = p.apply(farm_record())
    assert 'farm' not in out
    assert out['title'] == 'Complaint at [removed on request]: manure reached the creek yesterday'
    assert out['rules_ref'] == farm_record()['rules_ref'] and out['count'] == 12 and out['status'] == 'open'
    assert p.apply(other) == other


def test_the_smallest_block_request_that_once_rewrote_every_number():
    for scope in ({}, {'event_id': 'a:1'}):
        p = policy(entry('field', 'farm', scope))
        p.register([{'event_id': 'a:1', 'source_id': 'a', 'farm': {'record_kind': 'complaint'}},
                    {'counts': {'sewage': 2161, 'farm': 1}}])
        assert p.field_texts['request-001'] == set()
        out = p.apply({'count': 12, 'n': 2161})
        assert out == {'count': 12, 'n': 2161} and type(out['count']) is int and type(out['n']) is int
        assert p.apply({'event_id': 'a:1', 'kind': 'record_kind', 'what': 'complaint', 'n': 1}) == {
            'event_id': 'a:1', 'kind': 'record_kind', 'what': 'complaint', 'n': 1}


def test_true_false_null_and_punctuation_are_not_text():
    p = policy(entry('field', 'raw.flags'))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'flags': [True, False, None, '-', ' ', 'N/A']},
           'note': 'True or false - none of it', 'other': 'n/a', 'done': True}
    p.register([row])
    out = p.apply(row)
    assert 'flags' not in out['raw'] and out['note'] == 'True or false - none of it' and out['done'] is True
    assert out['other'] == '[removed on request]'          # a text value the request names is still removed


def test_a_removed_number_is_whole_and_stays_in_its_record(tmp_path):
    p = policy(entry('field', 'raw.count', {'event_id': 'a:1'}))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'count': 12}, 'animals': 12, 'animals_exact': 12.0,
           'year': 2012, 'ratio': 3.12, 'text': '12 cows; 2012; 3.12; 12.5; 1,200; lot 12.', 'counted': True}
    other = {'source_id': 'b', 'event_id': 'b:2', 'animals': 12, 'text': '12 cows'}
    p.register([row, other])
    out = p.apply(row)
    assert 'count' not in out['raw'] and out['counted'] is True
    # An equal number goes with its key: no text is put where a number stood.
    assert 'animals' not in out and 'animals_exact' not in out
    assert out['year'] == 2012 and out['ratio'] == 3.12
    assert out['text'] == '[removed on request] cows; 2012; 3.12; 12.5; 1,200; lot [removed on request].'
    assert p.apply(other) == other
    loose = {'totals': {'a': 12, 'b': 2012}, 'label': '12 records', 'when': '2026-12-21'}
    assert p.apply(json.loads(json.dumps(loose))) == loose
    (tmp_path / 'events.json').write_text(json.dumps({'events': [row, other], 'totals': {'a': 12}}))
    (tmp_path / 'events.csv').write_text('event_id,source_id,animals,year,note\na:1,a,12,2012,12 cows in 2012\n'
                                         'b:2,b,12,2012,12 cows\n')
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    written = json.loads((tmp_path / 'events.json').read_text())
    assert written['totals'] == {'a': 12} and written['events'][1] == other
    assert written['events'][0]['year'] == 2012 and 'animals' not in written['events'][0]
    lines = (tmp_path / 'events.csv').read_text().splitlines()
    assert lines[1] == 'a:1,a,[removed on request],2012,[removed on request] cows in 2012'
    assert lines[2] == 'b:2,b,12,2012,12 cows'


def test_a_number_written_as_text_matches_the_number_in_its_record():
    p = policy(entry('field', 'raw.count', {'event_id': 'a:1'}))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'count': '12'}, 'animals': 12, 'year': 2126}
    p.register([row])
    out = p.apply(row)
    assert 'animals' not in out and out['year'] == 2126
    # Outside the record a number is never rewritten, in whole or in part.
    assert p.apply({'count': 12, 'n': 2126}) == {'count': 12, 'n': 2126}


def test_one_operation_point_request_leaves_other_coordinates_alone():
    from export.removals import RemovalList
    p = RemovalList([entry('field', 'lat', {'operation_id': 'ex:1'})])
    ops = {'operations': [{'operation_id': 'ex:1', 'source_id': 'ex', 'source_key': '1', 'lat': 42.0, 'lon': -93.5,
                           'label': 'At 42.0, -93.5'},
                          {'operation_id': 'ex:2', 'source_id': 'ex', 'source_key': '2', 'lat': 42.0312, 'lon': -142.05}]}
    p.register(ops)
    out = p.apply(json.loads(json.dumps(ops)))['operations']
    assert 'lat' not in out[0] and 'lon' not in out[0]
    assert out[0]['label'] == 'At [removed on request], [removed on request]'
    assert out[1] == ops['operations'][1]
    box = {'bbox': [-142.05, 42.0312, 42.0], 'popup': 'near 142.05'}
    assert p.apply(json.loads(json.dumps(box))) == box


@pytest.mark.parametrize('scope', [{'event_id': 'a:1'}, {'source_id': 'a'}])
def test_a_scoped_field_request_keeps_a_same_named_key_that_names_no_record(scope):
    p = policy(entry('field', 'contact', scope))
    row = {'source_id': 'a', 'event_id': 'a:1', 'contact': 'Jane Example', 'advice_text': 'Ask Jane Example'}
    registry = {'operators': [{'slug': 'sample-utility', 'contact': 'Front desk'},
                              {'slug': 'other-utility', 'contact': 'Jane Example, clerk'}]}
    p.register([row, registry])
    out = p.apply(row)
    assert 'contact' not in out and out['advice_text'] == 'Ask [removed on request]'
    kept = p.apply(json.loads(json.dumps(registry)))['operators']
    # The key stays where no record is named; the removed text is replaced there all the same.
    assert kept[0] == {'slug': 'sample-utility', 'contact': 'Front desk'}
    assert kept[1] == {'slug': 'other-utility', 'contact': '[removed on request], clerk'}
    # Without a scope the request removes the key everywhere, as before.
    q = policy(entry('field', 'contact'))
    q.register([row, registry])
    assert all('contact' not in o for o in q.apply(json.loads(json.dumps(registry)))['operators'])


def test_a_block_request_through_publish_and_the_last_check(tmp_path):
    p = policy(entry('field', 'farm', {'event_id': 'a:1'}))
    rows = [farm_record(), farm_record('b:2', 'b')]
    p.register(rows + [aggregates()])
    (tmp_path / 'events.json').write_text(json.dumps({'events': rows, 'count': 2}))
    (tmp_path / 'meta.json').write_text(json.dumps(aggregates()))
    csv_text = 'event_id,source_id,animals,year,place\na:1,a,12,2012,Sample Dairy\nb:2,b,12,2012,Sample Dairy\n'
    (tmp_path / 'events.csv').write_text(csv_text)
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    assert json.loads((tmp_path / 'meta.json').read_text()) == aggregates()
    assert json.loads((tmp_path / 'events.json').read_text()) == {
        'events': [without_farm(rows[0]), rows[1]], 'count': 2}
    assert (tmp_path / 'events.csv').read_text().splitlines() == csv_text.splitlines()


def test_a_list_named_by_a_request_is_its_own_text():
    p = policy(entry('field', 'raw.callers', {'event_id': 'a:1'}))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'callers': ['Jane Example', {'name': 'John Sample'}]},
           'advice_text': 'Jane Example and John Sample called'}
    p.register([row])
    out = p.apply(row)
    # Each text item of the list is named; the nested object goes with the list and is looked for nowhere.
    assert 'callers' not in out['raw'] and out['advice_text'] == '[removed on request] and John Sample called'
    assert p.apply({'popup': 'Jane Example and John Sample'}) == {'popup': '[removed on request] and John Sample'}


def test_a_nested_object_repeating_its_record_s_source_stays_that_record_s():
    row = {'source_id': 'a', 'event_id': 'a:1', 'origin': {'source_id': 'a', 'contact': 'Jane Example'},
           'elsewhere': {'source_id': 'b', 'contact': 'Front desk'}}
    p = policy(entry('field', 'contact', {'event_id': 'a:1'}))
    p.register([row])
    out = p.apply(row)
    # The record's own nested object loses the field; an object of another source inside it is not that record.
    assert out['origin'] == {'source_id': 'a'} and out['elsewhere'] == {'source_id': 'b', 'contact': 'Front desk'}
    # Another event's request does not reach inside this record.
    q = policy(entry('text', 'Jane', {'event_id': 'a:2'}))
    assert q.apply(row) == row


def test_a_row_built_from_an_event_loses_the_number_removed_from_that_event():
    place = {'source_id': 'places-from-reports', 'event_ids': ['a:x', 'b:y'], 'lat': 42.12345, 'lon': -93.5,
             'label': 'Near 42.12345'}
    unrelated = {'source_id': 'places-from-reports', 'event_ids': ['b:y'], 'lat': 42.12345, 'lon': -93.5}
    registry = {'npdes_permit': 'XX0000001', 'lat': 42.12345, 'lon': -93.5}
    for scope in ({'event_id': 'a:x'}, {'source_id': 'a'}, {'source_id': 'a', 'event_id': 'a:x'}):
        p = policy(entry('field', 'lat', scope))
        row = {'event_id': 'a:x', 'source_id': 'a', 'lat': 42.12345, 'lon': -93.5}
        p.register([row, place, unrelated, registry])
        assert p.apply(row) == {'event_id': 'a:x', 'source_id': 'a', 'lon': -93.5}
        # The derived row lists the event: the equal number goes from it, and its digits where they stand whole.
        assert p.apply(dict(place)) == {'source_id': 'places-from-reports', 'event_ids': ['a:x', 'b:y'], 'lon': -93.5,
                                        'label': 'Near [removed on request]'}
        # A row built from other events, and a row that names no event, keep the same number.
        assert p.apply(dict(unrelated)) == unrelated and p.apply(dict(registry)) == registry


def test_a_replacement_that_holds_digits_is_put_in_like_any_other():
    p = policy(entry('field', 'raw.n', {'event_id': 'a:x'}, replacement='1'))
    row = {'event_id': 'a:x', 'source_id': 'a', 'raw': {'n': 12}, 'text': '12', 'more': '12 of 212'}
    p.register([row])
    out = p.apply(row)
    assert out['text'] == '1' and out['more'] == '1 of 212'


@pytest.mark.parametrize('text', ['1e12 12e3', 'a12b', 'r12ab34', 'x_12y', '12th', '212', '0.12', '12.5', '1,12,3'])
def test_a_number_is_not_found_inside_a_word_an_identifier_or_another_number(text):
    p = policy(entry('field', 'raw.n', {'event_id': 'a:x'}))
    row = {'event_id': 'a:x', 'source_id': 'a', 'raw': {'n': 12}, 'text': text}
    p.register([row])
    expected = '1,[removed on request],3' if text == '1,12,3' else text
    assert p.apply(row)['text'] == expected


def test_an_identifier_holding_a_removed_number_keeps_one_replacement(tmp_path):
    p = policy(entry('field', 'raw.n', {'event_id': '1:x'}))
    row = {'event_id': '1:x', 'source_id': '1', 'raw': {'n': 1}, 'note': '1 cow'}
    p.register([row])
    out = p.apply(row)
    assert out['note'] == '[removed on request] cow'
    # The identifiers hold the number as a whole token, so each gets one opaque replacement, used everywhere.
    assert out['source_id'] == p.aliases['1'] and out['event_id'] == p.aliases['1:x']
    assert '[' not in out['event_id'] and p.apply(row) == out
    (tmp_path / 'events.json').write_text(json.dumps({'events': [row]}))
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    assert json.loads((tmp_path / 'events.json').read_text())['events'][0]['event_id'] == out['event_id']


def test_a_number_is_never_exchanged_for_an_identifier_s_replacement():
    p = policy(entry('field', 'raw.n', {'source_id': '12'}))
    row = {'event_id': '12:x', 'source_id': '12', 'raw': {'n': 12}}
    summary = {'source_id': '12', 'count': 12, 'share': 12.0}
    p.register([row, summary])
    out = p.apply(dict(summary))
    assert out['count'] == 12 and type(out['count']) is int and out['share'] == 12.0


def test_a_scoped_request_on_a_column_of_the_compact_index_keeps_the_event(tmp_path, capsys):
    p = policy(entry('field', 'lat', {'event_id': 'a:x'}))
    path = tmp_path / 'events-index.json'
    path.write_text(json.dumps({'fields': ['event_id', 'lat', 'lon'], 'rows': [['a:x', 42, -93.5], ['a:y', 41, -93.5]],
                                'count': 2}))
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    assert json.loads(path.read_text()) == {'fields': ['event_id', 'lat', 'lon'],
                                            'rows': [['a:x', None, -93.5], ['a:y', 41, -93.5]], 'count': 2}
    assert 'requested removal' not in capsys.readouterr().out


def test_an_equal_number_goes_whatever_the_replacement_says(tmp_path):
    p = policy(entry('field', 'raw.n', {'event_id': 'a:x'}, replacement='secret'),
               {**entry('text', 'secret'), 'id': 'request-002'})
    row = {'event_id': 'a:x', 'source_id': 'a', 'raw': {'n': 12}, 'copy': 12, 'pair': [12, 7], 'text': '12 head'}
    p.register([row])
    out = p.apply(row)
    # A key goes; a place in a list stays, empty, so the list keeps its order.
    assert 'copy' not in out and out['pair'] == [None, 7] and out['text'] == '[removed on request] head'
    (tmp_path / 'events.json').write_text(json.dumps({'events': [row]}))
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    assert json.loads((tmp_path / 'events.json').read_text())['events'][0] == out


def test_numbers_are_compared_exactly():
    p = policy(entry('field', 'raw.n', {'event_id': 'a:x'}))
    row = {'event_id': 'a:x', 'source_id': 'a', 'raw': {'n': '9007199254740993.0'}, 'near': 9007199254740992,
           'same': 9007199254740993, 'zero': 0}
    p.register([row])
    out = p.apply(row)
    assert out['near'] == 9007199254740992 and 'same' not in out and out['zero'] == 0
    q = policy(entry('field', 'raw.n', {'event_id': 'a:x'}))
    row = {'event_id': 'a:x', 'source_id': 'a', 'raw': {'n': '042'}, 'a': 42, 'b': 42.0, 'c': 4.2, 'd': 420}
    q.register([row])
    out = q.apply(row)
    assert 'a' not in out and 'b' not in out and out['c'] == 4.2 and out['d'] == 420


def test_the_last_check_names_a_request_on_a_nested_object(tmp_path, capsys):
    p = policy(entry('field', 'farm', {'event_id': 'a:1'}),
               {**entry('field', 'raw.count', {'event_id': 'a:1'}), 'id': 'request-002'})
    row = {**farm_record(), 'raw': {'count': 7}}
    p.register([row])
    (tmp_path / 'events.json').write_text(json.dumps({'events': [row]}))
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    said = capsys.readouterr().out
    assert said.count('request-001 names a nested object') == 1 and 'request-002' not in said
    assert 'Sample Dairy' not in said and 'farm' not in said.replace('requested removal', '')


def test_a_number_of_a_row_built_from_events_is_no_event_s_number():
    # A count on the built row is removed where the request names it; it is not then looked for in the events.
    p = policy(entry('field', 'report_count'))
    place = {'event_ids': ['a:x', 'a:y'], 'report_count': 12}
    event = {'event_id': 'a:y', 'source_id': 'a', 'volume_gal': 12, 'note': '12 gallons'}
    p.register([place, event])
    assert p.apply(dict(place)) == {'event_ids': ['a:x', 'a:y']} and p.apply(dict(event)) == event


def test_a_number_removed_from_one_event_in_an_operation_s_list_stays_with_that_event():
    p = policy(entry('field', 'raw.n'))
    op = {'operation_id': 'a:o', 'source_id': 'a', 'source_key': 'o', 'head': 12,
          'releases': [{'event_id': 'a:x', 'raw': {'n': 12}, 'copy': 12}, {'event_id': 'a:y', 'copy': 12}]}
    p.register([op])
    out = p.apply(json.loads(json.dumps(op)))
    assert out['releases'] == [{'event_id': 'a:x', 'raw': {}}, {'event_id': 'a:y', 'copy': 12}] and out['head'] == 12


@pytest.mark.parametrize('text, expected', [
    ('1e-12', '1e-12'), ('-12', '-12'), ('at -12 and (-12)', 'at -12 and (-12)'), ('x=-12', 'x=-12'),
    ('2026-12-21', '2026-[removed on request]-21'), ('lot-12', 'lot-[removed on request]'),
    ('5 - 12', '5 - [removed on request]'), ('+12', '+[removed on request]')])
def test_a_negative_number_and_an_exponent_are_other_numbers(text, expected):
    p = policy(entry('field', 'raw.n', {'event_id': 'a:x'}))
    row = {'event_id': 'a:x', 'source_id': 'a', 'raw': {'n': 12}, 'text': text, 'minus': -12}
    p.register([row])
    out = p.apply(row)
    assert out['text'] == expected and out['minus'] == -12


def test_a_negative_number_is_found_whole():
    p = policy(entry('field', 'raw.lon', {'event_id': 'a:x'}))
    row = {'event_id': 'a:x', 'source_id': 'a', 'raw': {'lon': -93.5}, 'text': '42.5,-93.5 and 93.5', 'lon': -93.5,
           'east': 93.5}
    p.register([row])
    out = p.apply(row)
    assert out['text'] == '42.5,[removed on request] and 93.5' and 'lon' not in out and out['east'] == 93.5


def test_long_numbers_are_compared_digit_for_digit():
    p = policy(entry('field', 'raw.n', {'event_id': 'a:x'}))
    row = {'event_id': 'a:x', 'source_id': 'a', 'raw': {'n': 10000000000000000000000000001},
           'copy': 10000000000000000000000000002, 'same': 10000000000000000000000000001}
    p.register([row])
    out = p.apply(row)
    assert out['copy'] == 10000000000000000000000000002 and 'same' not in out


def test_a_number_a_text_request_rewrites_is_text_every_request_reads(tmp_path):
    p = policy(entry('text', '12', replacement='Sample'), {**entry('field', 'raw.name'), 'id': 'request-002'})
    row = {'event_id': 'a:x', 'source_id': 'a', 'raw': {'name': 'Sample'}, 'count': 12}
    p.register([row])
    assert p.apply(row)['count'] == '[removed on request]'
    (tmp_path / 'events.json').write_text(json.dumps({'events': [row]}))
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    assert json.loads((tmp_path / 'events.json').read_text())['events'][0]['count'] == '[removed on request]'


def test_a_number_in_a_history_interval_leaves_the_interval_standing():
    p = policy(entry('field', 'raw.n', {'event_id': 'a:x'}))
    row = {'event_id': 'a:x', 'source_id': 'a', 'raw': {'n': 12}}
    p.register([row])
    history = {'intervals': {'sample-water': [[12, 13, 'red', 'rule', 'a:x'], [12, 13, 'red', 'rule', 'a:y']]}}
    assert p.apply(history) == {'intervals': {'sample-water': [[None, 13, 'red', 'rule', 'a:x'],
                                                               [12, 13, 'red', 'rule', 'a:y']]}}


def test_a_requested_key_left_with_no_value_is_still_a_residual_outside_the_compact_index(tmp_path, capsys):
    p = policy(entry('field', 'private_key', {'event_id': 'a:x'}))
    path = tmp_path / 'one.json'
    path.write_text(json.dumps({'event_id': 'a:x', 'source_id': 'a', 'private_key': None, 'kept': 1}))
    # The last check alone, on a file no request was applied to: the key is found and the record withdrawn.
    assert p.enforce(tmp_path) == 1
    assert 'private_key' not in path.read_text()


# A value a field request names is found as a whole word or phrase; a key is renamed only when it is the value.

def test_a_named_common_word_is_not_found_inside_other_words_or_keys(tmp_path):
    p = policy(entry('field', 'raw.reached', {'event_id': 'a:1'}))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'reached': 'No'}, 'note': 'Notified the county; no fish kill',
           'north': 'North Fork, Nome', 'answer': 'no'}
    loose = {'note': 'Notified at noon', 'none': 1, 'label': 'Yes or no', 'snow': ['no', 'nothing']}
    other = {'source_id': 'b', 'event_id': 'b:2', 'note': 'no report'}
    p.register([row, loose, other])
    out = p.apply(row)
    assert 'reached' not in out['raw']
    assert out['note'] == 'Notified the county; [removed on request] fish kill'
    assert out['north'] == 'North Fork, Nome' and out['answer'] == '[removed on request]'
    # An object that names no record: the word goes where it stands alone, its keys and other words stay.
    assert p.apply(json.loads(json.dumps(loose))) == {
        'note': 'Notified at noon', 'none': 1, 'label': 'Yes or [removed on request]',
        'snow': ['[removed on request]', 'nothing']}
    assert p.apply(other) == other                       # a record of another event is not reached
    (tmp_path / 'events.json').write_text(json.dumps({'events': [row, other], 'notes': loose}))
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    written = json.loads((tmp_path / 'events.json').read_text())
    assert set(written['notes']) == set(loose) and set(written['events'][0]) == set(row)
    assert written['events'][1] == other


def test_a_key_is_renamed_only_when_it_is_the_named_value():
    p = policy(entry('field', 'raw.owner', {'event_id': 'a:1'}))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'owner': 'Jane Example'},
           'by_owner': {'Jane Example': 3, 'jane example': 4, 'Jane Example notes': 5, 'Jane Examples': 6}}
    p.register([row])
    out = p.apply(row)
    assert out['by_owner'] == {'[removed on request]': 4, 'Jane Example notes': 5, 'Jane Examples': 6}
    q = policy(entry('field', 'raw.owner', {'event_id': 'a:1'}, case_sensitive=True))
    q.register([row])
    assert q.apply(row)['by_owner'] == {'[removed on request]': 3, 'jane example': 4, 'Jane Example notes': 5,
                                        'Jane Examples': 6}


@pytest.mark.parametrize('value, text, expected', [
    ('(212) 555-0123', 'call(212) 555-0123 now; (212) 555-0123now', 'call[removed on request] now; (212) 555-0123now'),
    ('(212) 555-0123', 'call (212) 555-01234', 'call (212) 555-01234'),
    ('N/A', 'ON/AT and n/a', 'ON/AT and [removed on request]'),
    ('Jane Example', 'JaneExample; jane example; Jane Examples; jane_example; Jane-Example',
     'JaneExample; [removed on request]; Jane Examples; jane_example; Jane-Example'),
    ('Example', 'jane@example.org, Example_Farm, Examples', 'jane@[removed on request].org, [removed on request]_Farm, Examples'),
    ('City', 'City of Sample; Publicity; city', '[removed on request] of Sample; Publicity; [removed on request]')])
def test_a_named_value_stands_as_a_whole_word_or_phrase(value, text, expected):
    p = policy(entry('field', 'raw.v', {'event_id': 'a:1'}))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'v': value}, 'text': text}
    p.register([row])
    assert p.apply(row)['text'] == expected
    assert p.apply({'text': text}) == {'text': expected}  # the same where no record is named


def test_a_named_number_written_as_text_is_a_number():
    p = policy(entry('field', 'raw.premise', {'event_id': 'a:1'}))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'premise': ' 12 '}, 'text': 'Premise 12, built 2012',
           'when': '2026-12-21', 'units': 12}
    loose = {'when': '2026-12-21', 'label': '12 records', 'count': 12, '12': 'twelve'}
    other = {'source_id': 'a', 'event_id': 'a:2', 'text': 'Premise 12'}
    p.register([row, loose, other])
    out = p.apply(row)
    assert 'premise' not in out['raw'] and 'units' not in out
    assert out['text'] == 'Premise [removed on request], built 2012'
    assert out['when'] == '2026-[removed on request]-21'    # a whole number in its own record's text
    # Outside its record it is looked for nowhere: dates, labels, counts and keys keep their digits.
    assert p.apply(json.loads(json.dumps(loose))) == loose and p.apply(other) == other
    assert p.field_texts['request-001'] == set()


def test_a_text_request_is_still_a_literal_found_inside_words():
    p = policy(entry('text', 'no', {'event_id': 'a:1'}))
    row = {'source_id': 'a', 'event_id': 'a:1', 'text': 'Notified', 'note': 1}
    assert p.apply(row) == {'source_id': 'a', 'event_id': 'a:1', 'text': '[removed on request]tified',
                            '[removed on request]te': 1}


def test_a_csv_header_keeps_its_name_unless_it_is_the_named_value(tmp_path):
    p = policy(entry('field', 'raw.kind', {'event_id': 'a:1'}))
    p.register([{'source_id': 'a', 'event_id': 'a:1', 'raw': {'kind': 'note'}}])
    path = tmp_path / 'rows.csv'
    path.write_text('event_id,notes,footnote,note label,text\na:1,a note here,x,l,noted\nb:2,a note there,y,m,note\n')
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    lines = path.read_text().splitlines()
    assert lines[0] == 'event_id,notes,footnote,note label,text'
    assert lines[1] == 'a:1,a [removed on request] here,x,l,noted' and lines[2] == 'b:2,a note there,y,m,note'
    # A header that IS the value is renamed; the last check finds it even with no row under it.
    q = policy(entry('field', 'raw.kind'))
    q.register([{'source_id': 'a', 'event_id': 'a:1', 'raw': {'kind': 'note'}}])
    path.unlink()
    bare = tmp_path / 'bare.csv'
    bare.write_text('note,note label\n')
    assert q.enforce(tmp_path) >= 1
    assert bare.read_text().splitlines()[0] == '[removed on request],note label'


def test_a_compact_index_is_walked_as_before_with_its_column_names_as_keys(tmp_path):
    path = tmp_path / 'events-index.json'
    # A column named for a removed record goes, as before.
    p = policy(entry('record', 'a:1'))
    path.write_text(json.dumps({'fields': ['event_id', 'a:1'], 'rows': [], 'count': 0}))
    p.publish(tmp_path)
    assert json.loads(path.read_text())['fields'] == ['event_id'] and p.enforce(tmp_path) == 0
    # A request with a scope leaves another source's index alone, header and cells.
    p = policy(entry('text', 'note', {'source_id': 'a'}))
    body = {'source_id': 'b', 'fields': ['event_id', 'note'], 'rows': [['b:2', 'safe']], 'count': 1}
    path.write_text(json.dumps(body))
    p.publish(tmp_path)
    assert json.loads(path.read_text()) == body and p.enforce(tmp_path) == 0
    # A file no request touches keeps its order: the frame is not rebuilt around `fields`.
    p = policy(entry('text', 'UNMATCHED'))
    path.write_text(json.dumps({'built': 'x', 'fields': ['note'], 'count': 1, 'rows': [['safe']]}))
    p.publish(tmp_path)
    assert path.read_text() == '{"built":"x","fields":["note"],"count":1,"rows":[["safe"]]}'


def test_a_request_that_takes_a_compact_index_s_own_frame_stops_the_export(tmp_path):
    p = policy(entry('text', 'fields'))
    path = tmp_path / 'events-index.json'
    path.write_text(json.dumps({'fields': ['note'], 'rows': [['safe']], 'count': 1}))
    with pytest.raises(ValueError):
        p.publish(tmp_path)


def test_a_warning_never_prints_a_removed_number_found_where_no_record_is_named(tmp_path, capsys):
    p = policy(entry('field', 'raw.phone'))
    path = tmp_path / '5155550147.json'
    path.write_text(json.dumps({'raw': {'phone': '5155550147'}, 'kept': 1}))
    p.register([json.loads(path.read_text())])
    assert p.enforce(tmp_path) >= 1
    said = capsys.readouterr().out
    assert 'requested removal' in said and '5155550147' not in said


@pytest.mark.parametrize('value, other', [
    ('I', '\u0131'), ('I', 'i'), ('STRASSE', 'stra\u00dfe'), ('STRASSE', 'strasse'), ('\u00df', 'SS'), ('\u00df', '\u00df'),
    ('Jane Example', 'Jane  Example'), ('Jane Example', 'JANE EXAMPLE'), ('Jane Example', 'Jane Example notes')])
@pytest.mark.parametrize('case_sensitive', [False, True])
def test_a_key_follows_the_same_case_rule_as_a_value(value, other, case_sensitive):
    p = policy(entry('field', 'raw.v', {'event_id': 'a:1'}, case_sensitive=case_sensitive))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'v': value}, 'by': {other: 1}, 'text': other}
    p.register([row])
    out = p.apply(row)
    # A key is renamed exactly when the same spelling, standing alone as a value, is the named value.
    whole = out['text'] == '[removed on request]'
    assert out['by'] == ({'[removed on request]': 1} if whole else {other: 1})
    hits = set()
    p._walk({'source_id': 'a', 'event_id': 'a:1', 'by': {other: 1}}, {}, check=True, hits=hits)
    assert bool(hits) == whole


def test_a_compact_index_column_keeps_its_name_and_its_cells(tmp_path, capsys):
    p = policy(entry('field', 'raw.kind', {'event_id': 'a:1'}))
    p.register([{'source_id': 'a', 'event_id': 'a:1', 'raw': {'kind': 'event'}}])
    path = tmp_path / 'events-index.json'
    body = {'fields': ['event_id', 'note', 'kind'], 'rows': [['a:1', 'an event here', 'x'], ['b:2', 'event', 'y']],
            'count': 2}
    path.write_text(json.dumps(body))
    p.publish(tmp_path)
    assert p.enforce(tmp_path) == 0
    assert json.loads(path.read_text()) == {
        'fields': ['event_id', 'note', 'kind'],
        'rows': [['a:1', 'an [removed on request] here', 'x'], ['b:2', 'event', 'y']], 'count': 2}
    assert 'requested removal' not in capsys.readouterr().out
    # A column that IS the named value is renamed, in the header and for every row alike.
    q = policy(entry('field', 'raw.kind'))
    q.register([{'source_id': 'a', 'event_id': 'a:1', 'raw': {'kind': 'note'}}])
    path.write_text(json.dumps(body))
    q.publish(tmp_path)
    assert q.enforce(tmp_path) == 0
    assert json.loads(path.read_text()) == {
        'fields': ['event_id', '[removed on request]', 'kind'],
        'rows': [['a:1', 'an event here', 'x'], ['b:2', 'event', 'y']], 'count': 2}


def test_a_file_that_is_not_text_is_read_by_the_same_rule(tmp_path):
    p = policy(entry('field', 'raw.reached', {'event_id': 'a:1'}))
    p.register([{'source_id': 'a', 'event_id': 'a:1', 'raw': {'reached': 'No'}}])
    inside, alone = tmp_path / 'inside.bin', tmp_path / 'alone.bin'
    inside.write_bytes(b'\xffNotified at noon')
    alone.write_bytes(b'\xffanswer: no')
    assert p._file(inside, check=True) == (b'\xffNotified at noon', set())
    assert p._file(alone, check=True) == (None, {'request-001'})


def test_blanks_around_a_named_value_are_not_part_of_it():
    p = policy(entry('field', 'raw.owner', {'event_id': 'a:1'}))
    row = {'source_id': 'a', 'event_id': 'a:1', 'raw': {'owner': '  Jane Example \n'}, 'text': 'Owner: Jane Example.'}
    p.register([row])
    assert p.apply(row)['text'] == 'Owner: [removed on request].'
