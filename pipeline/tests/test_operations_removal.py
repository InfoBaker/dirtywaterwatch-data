"""Requested removals reach feeding-operation records: by identifier, by field on one operation, by literal
text; counts are recomputed from what remains. Every list and record here is invented."""
import copy
import csv
import importlib.util
import io
import json
from pathlib import Path

import pytest

import common
from export.operation_counts import check_operation_counts, operation_counts, recount_operations
from export.removals import RemovalList

ROOT = Path(__file__).resolve().parents[2]


def request(kind, match, scope=None, rid='request-op-1', **kw):
    return {'id': rid, 'added': '2026-12-21', 'kind': kind, 'match': match, 'scope': scope or {}, **kw}


def operation(key, name, address='1 Example Road', lat=41.5, lon=-93.5, status='in_force', releases=()):
    return {'operation_id': f'ex-afo:{key}', 'source_id': 'ex-afo', 'source_key': key, 'state': 'IA',
            'name_as_written': name, 'address_as_written': address, 'town_as_written': 'Exampleton',
            'county_as_written': 'Example', 'lat': lat, 'lon': lon, 'point_basis': 'site', 'point_words': None,
            'animals_as_written': [{'kind': 'Cattle', 'head': 100}], 'norm': {'family': 'cattle', 'status': status},
            'releases': list(releases)}


def state_payload():
    ops = [operation('1001', 'Example Farm LLC', releases=['ev-src:7']),
           operation('1002', 'Sample Acres', releases=['ev-src:7', 'ev-src:8']),
           operation('1003', 'Example Feeders', status='not_in_force')]
    return {'state': 'IA', 'sources': [{'source_id': 'ex-afo'}], 'count': len(ops), 'operations': ops}


def index_payload():
    return {'IA': {'count_drawn': 2, 'count_listed': 3, 'count_not_in_force': 1, 'count_epa_unpermitted': 0,
                   'sources': [{'source_id': 'ex-afo', 'read_at': '2026-12-21T00:00:00Z'}]}}


def by_id(payload):
    return {o['operation_id']: o for o in payload['operations']}


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode()


def write_export(root, payload=None):
    payload = payload or state_payload()
    (root / 'operations').mkdir(parents=True, exist_ok=True)
    (root / 'operations' / 'ia.json').write_text(json.dumps(payload))
    (root / 'operations' / 'index.json').write_text(json.dumps(index_payload()))
    buf = io.StringIO(newline='')
    w = csv.DictWriter(buf, fieldnames=['operation_id', 'source_id', 'name_as_written', 'address_as_written'],
                       extrasaction='ignore')
    w.writeheader()
    w.writerows(payload['operations'])
    (root / 'operations-ia.csv').write_text(buf.getvalue())
    compact_fields = ['operation_id', 'source_id', 'name_as_written']
    (root / 'operations-compact.json').write_text(json.dumps(
        {'fields': compact_fields, 'rows': [[o[k] for k in compact_fields] for o in payload['operations']],
         'count': len(payload['operations'])}))


def read(root, name):
    return json.loads((root / name).read_text())


# 1. Identity


def test_record_request_by_operation_id_removes_it_everywhere(tmp_path):
    p = RemovalList([request('record', 'ex-afo:1001')])
    original = state_payload()
    write_export(tmp_path, original)
    p.publish(tmp_path)
    out = read(tmp_path, 'operations/ia.json')
    assert set(by_id(out)) == {'ex-afo:1002', 'ex-afo:1003'}
    assert out['count'] == 2
    # Every other record is byte for byte the record it was.
    for oid, record in by_id(out).items():
        assert dump(record) == dump(by_id(original)[oid])
    assert 'ex-afo:1001' not in (tmp_path / 'operations-ia.csv').read_text()
    assert 'Example Farm LLC' not in (tmp_path / 'operations-ia.csv').read_text()
    assert 'ex-afo:1002,ex-afo,Sample Acres,1 Example Road' in (tmp_path / 'operations-ia.csv').read_text()
    compact = read(tmp_path, 'operations-compact.json')
    assert [r[0] for r in compact['rows']] == ['ex-afo:1002', 'ex-afo:1003'] and compact['count'] == 2
    # The requests leave the index's counts as stated; the count check rejects them until they are recomputed.
    index = read(tmp_path, 'operations/index.json')
    assert index == index_payload()
    with pytest.raises(ValueError):
        check_operation_counts({'IA': out}, index)
    recount_operations({'IA': out}, index)
    check_operation_counts({'IA': out}, index)
    assert index['IA']['count_listed'] == 2
    assert p.enforce(tmp_path) == 0


def test_record_request_reaches_an_operation_in_any_list_and_a_geojson_feature():
    p = RemovalList([request('record', 'ex-afo:1001')])
    nested = {'anything': [{'operation_id': 'ex-afo:1001', 'note': 'x'}, {'operation_id': 'ex-afo:10011'}],
              'features': [{'type': 'Feature', 'properties': {'operation_id': 'ex-afo:1001'}, 'geometry': None}]}
    out = p.apply(nested)
    assert out == {'anything': [{'operation_id': 'ex-afo:10011'}], 'features': []}


def test_literal_text_record_request_selects_an_operation_by_its_source_record():
    p = RemovalList([request('record', 'example farm llc')])
    payload = state_payload()
    p.register(payload)
    assert 'ex-afo:1001' in p.removed_ids and 'ex-afo:1002' not in p.removed_ids
    out = p.apply(copy.deepcopy(payload))
    assert set(by_id(out)) == {'ex-afo:1002', 'ex-afo:1003'}
    # A derived copy without source_key is withdrawn by identity, never by shared wording.
    assert p.apply({'operation_id': 'ex-afo:1001'}) is None
    assert p.apply({'note': 'Example Farm LLC'}) == {'note': 'Example Farm LLC'}


@pytest.mark.parametrize('scope', [{'operation_id': 'ex-afo:1001'},
                                   {'source_id': 'ex-afo', 'operation_id': 'ex-afo:1001'}])
def test_scoped_record_and_text_requests_leave_other_operations(scope):
    p = RemovalList([request('text', '1 Example Road', scope)])
    out = p.apply(copy.deepcopy(state_payload()))
    assert by_id(out)['ex-afo:1001']['address_as_written'] == '[removed on request]'
    assert by_id(out)['ex-afo:1002'] == by_id(state_payload())['ex-afo:1002']
    # A known other source keeps the same words.
    assert p.apply({'source_id': 'other', 'note': '1 Example Road'}) == {'source_id': 'other', 'note': '1 Example Road'}


@pytest.mark.parametrize('scope', [
    {'operation_id': 'ex-afo'},                                 # no key
    {'operation_id': 'ex-afo: 1001'},                           # space in the key
    {'operation_id': ''},
    {'source_id': 'other', 'operation_id': 'ex-afo:1001'},      # disagrees
    {'event_id': 'ex-afo:1001', 'operation_id': 'ex-afo:1001'},  # an event or an operation, never both
    {'operation_ids': 'ex-afo:1001'},
])
def test_invalid_operation_scopes_are_rejected(scope, tmp_path, monkeypatch, capsys):
    with pytest.raises(ValueError):
        RemovalList([request('field', 'address_as_written', scope)])
    cli = load_cli()
    remote = []
    monkeypatch.setattr(cli, 'transfer', lambda action, path: (
        path.write_text(json.dumps(remote)) if action == 'get' else remote.extend(json.loads(path.read_text()))
    ) or True)
    added = tmp_path / 'entry.json'
    added.write_text(json.dumps(request('field', 'address_as_written', scope)))
    assert cli.main(['add', '--file', str(added)]) == 1
    assert remote == []
    err = capsys.readouterr().err
    assert 'ex-afo' not in err and 'address_as_written' not in err


def test_valid_operation_scope_is_accepted_by_the_list_tool(tmp_path, monkeypatch):
    cli = load_cli()
    remote = []
    def transfer(action, path):
        if action == 'get':
            path.write_text(json.dumps(remote))
        else:
            remote[:] = json.loads(path.read_text())
        return True
    monkeypatch.setattr(cli, 'transfer', transfer)
    for n, scope in enumerate([{'operation_id': 'ex-afo:1001'},
                               {'source_id': 'ex-afo', 'operation_id': 'ex-afo:1001'}]):
        added = tmp_path / f'entry{n}.json'
        added.write_text(json.dumps(request('field', 'address_as_written', scope, rid=f'request-op-{n}')))
        assert cli.main(['add', '--file', str(added)]) == 0
    assert [e['scope'] for e in remote] == [{'operation_id': 'ex-afo:1001'},
                                            {'source_id': 'ex-afo', 'operation_id': 'ex-afo:1001'}]


def load_cli():
    spec = importlib.util.spec_from_file_location('removal_cli_ops', ROOT / 'scripts/removal_list.py')
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    return cli


# 2. A field request on one operation


def test_field_request_on_one_operation_leaves_the_same_field_of_another():
    p = RemovalList([request('field', 'address_as_written', {'operation_id': 'ex-afo:1001'})])
    payload = state_payload()
    p.register(payload)
    out = p.apply(copy.deepcopy(payload))
    assert 'address_as_written' not in by_id(out)['ex-afo:1001']
    assert by_id(out)['ex-afo:1002'] == by_id(payload)['ex-afo:1002']
    assert by_id(out)['ex-afo:1003'] == by_id(payload)['ex-afo:1003']
    rest = {k: v for k, v in by_id(payload)['ex-afo:1001'].items() if k != 'address_as_written'}
    assert by_id(out)['ex-afo:1001'] == rest
    # Its text leaves copies derived from the field that carry no other identity.
    assert p.apply({'popup': 'At 1 Example Road'}) == {'popup': 'At [removed on request]'}
    assert p.apply({'operation_id': 'ex-afo:1001', 'popup': 'At 1 Example Road'})['popup'] == 'At [removed on request]'
    # A field of the same name on a record of another source stays.
    other = {'event_id': 'ev-src:7', 'source_id': 'ev-src', 'address_as_written': '1 Example Road'}
    assert p.apply(copy.deepcopy(other)) == other


@pytest.mark.parametrize('named', ['lat', 'lon', 'LAT'])
def test_a_point_is_removed_whole_from_one_operation(named):
    p = RemovalList([request('field', named, {'operation_id': 'ex-afo:1001'})])
    payload = state_payload()
    by_id(payload)['ex-afo:1002'].update(lat=42.25, lon=-94.25)
    p.register(payload)
    out = p.apply(copy.deepcopy(payload))
    first = by_id(out)['ex-afo:1001']
    assert 'lat' not in first and 'lon' not in first and first['point_basis'] == 'site'
    assert by_id(out)['ex-afo:1002'] == by_id(payload)['ex-afo:1002']
    assert by_id(out)['ex-afo:1003'] == by_id(payload)['ex-afo:1003']


def test_scoped_field_request_in_a_published_file(tmp_path):
    p = RemovalList([request('field', 'address_as_written', {'operation_id': 'ex-afo:1002'})])
    write_export(tmp_path)
    p.publish(tmp_path)
    out = read(tmp_path, 'operations/ia.json')
    assert 'address_as_written' not in by_id(out)['ex-afo:1002']
    assert by_id(out)['ex-afo:1001'] == by_id(state_payload())['ex-afo:1001']
    rows = list(csv.DictReader(io.StringIO((tmp_path / 'operations-ia.csv').read_text())))
    assert [r['address_as_written'] for r in rows] == ['1 Example Road', '', '1 Example Road']
    assert p.enforce(tmp_path) == 0


# 3. Counts after removal


def test_counts_are_recomputed_from_the_records_that_remain(tmp_path):
    p = RemovalList([request('record', 'ex-afo:1001')])
    payload = p.apply(state_payload())
    payload['count'] = 3  # as an exporter might have stated it before the requests
    index = index_payload()
    with pytest.raises(ValueError):
        check_operation_counts({'IA': payload}, index)
    recount_operations({'IA': payload}, index)
    assert payload['count'] == 2
    assert {k: index['IA'][k] for k in ('count_drawn', 'count_listed', 'count_not_in_force')} == \
        {'count_drawn': 1, 'count_listed': 2, 'count_not_in_force': 1}
    assert index['IA']['sources'] == index_payload()['IA']['sources']
    check_operation_counts({'IA': payload}, index)


def test_count_check_fails_on_any_wrong_count():
    payload = state_payload()
    index = index_payload()
    check_operation_counts({'IA': payload}, index)
    for key, value in [('count_drawn', 3), ('count_listed', 2), ('count_not_in_force', 0),
                       ('count_epa_unpermitted', 1)]:
        wrong = copy.deepcopy(index)
        wrong['IA'][key] = value
        with pytest.raises(ValueError) as err:
            check_operation_counts({'IA': payload}, wrong)
        assert 'Example' not in str(err.value)
    with pytest.raises(ValueError):
        check_operation_counts({'IA': {**payload, 'count': 4}}, index)
    with pytest.raises(ValueError):
        check_operation_counts({'IA': payload}, {})
    # A state emptied by removals counts nothing.
    assert operation_counts(None) == {'count_drawn': 0, 'count_listed': 0, 'count_not_in_force': 0,
                                      'count_epa_unpermitted': 0}


def test_drawn_needs_a_whole_point_a_drawn_status_and_a_mapped_source():
    payload = state_payload()
    del by_id(payload)['ex-afo:1001']['lon']
    assert operation_counts(payload)['count_drawn'] == 1
    assert operation_counts(payload, unmapped_sources={'ex-afo'})['count_drawn'] == 0
    by_id(payload)['ex-afo:1002']['norm']['status'] = 'not_stated'
    # no status is drawn only on a list that holds current permits alone
    assert operation_counts(payload)['count_drawn'] == 0
    assert operation_counts(payload, current_sources={'ex-afo'})['count_drawn'] == 1
    assert operation_counts(payload, unmapped_sources={'ex-afo'}, current_sources={'ex-afo'})['count_drawn'] == 0


@pytest.mark.parametrize('status,current,drawn', [('in_force', False, True), ('in_force', True, True),
                                                  ('not_stated', False, False), ('not_stated', True, True),
                                                  ('not_in_force', True, False)])
def test_not_stated_is_drawn_only_on_a_list_of_current_permits(status, current, drawn):
    from export.operation_counts import is_drawn
    op = operation('1001', 'Example Farm LLC', status=status)
    current_sources = iter(['ex-afo']) if current else ()
    assert is_drawn(op, frozenset(), frozenset(current_sources)) is drawn
    payload = {'state': 'IA', 'sources': [], 'count': 1, 'operations': [op]}
    index = {'IA': {}}
    recount_operations({'IA': payload}, index, current_sources=['ex-afo'] if current else ())
    assert index['IA']['count_drawn'] == int(drawn)
    check_operation_counts({'IA': payload}, index, current_sources=['ex-afo'] if current else ())
    with pytest.raises(ValueError):
        check_operation_counts({'IA': payload}, index, current_sources=() if current else ['ex-afo']) \
            if status == 'not_stated' else (_ for _ in ()).throw(ValueError())


def test_a_removed_record_corrects_a_matching_envelope_count():
    p = RemovalList([request('record', 'ex-afo:1003')])
    assert p.apply(state_payload())['count'] == 2


# 4. Lists of releases


def test_a_removed_operation_takes_its_releases():
    p = RemovalList([request('record', 'ex-afo:1002')])
    out = p.apply(state_payload())
    assert 'ev-src:8' not in json.dumps(out)
    assert by_id(out)['ex-afo:1001']['releases'] == ['ev-src:7']


# 5. The input pass


def test_operation_state_files_are_registered_before_any_derived_file(tmp_path, monkeypatch):
    from build.removal_inputs import publication_inputs
    data = tmp_path / 'data'
    (data / 'build' / 'operations').mkdir(parents=True)
    monkeypatch.setattr(common, 'DATA_DIR', data)
    p = RemovalList([request('record', 'Sample Acres', rid='request-op-1'),
                     request('field', 'address_as_written', {'operation_id': 'ex-afo:1003'}, rid='request-op-2')])
    common.write_json(data / 'build' / 'operations' / 'ex-afo.json',
                      [operation('1002', 'Sample Acres'), operation('1003', 'Example Feeders', address='3 Sample Lane')])
    monkeypatch.setattr(RemovalList, 'load', lambda: p)
    seen = {}

    @publication_inputs
    def derive():
        seen['removed'] = set(p.removed_ids)
        seen['operations'] = dict(p.operations)
        # A derived copy without the source record's text, written after registration.
        return p.apply({'operations': [{'operation_id': 'ex-afo:1002'}, {'operation_id': 'ex-afo:1003'}],
                        'popup': 'Feeders at 3 Sample Lane'})

    out = derive()
    assert seen['removed'] == {'ex-afo:1002'}
    assert seen['operations'] == {'ex-afo:1002': 'ex-afo', 'ex-afo:1003': 'ex-afo'}
    assert out == {'operations': [{'operation_id': 'ex-afo:1003'}], 'popup': 'Feeders at [removed on request]'}


# 6. The backstop


def test_backstop_withdraws_a_removed_operation_written_after_publication(tmp_path, capsys):
    p = RemovalList([request('record', 'ex-afo:1001')])
    write_export(tmp_path)
    p.publish(tmp_path)
    (tmp_path / 'late.json').write_text(json.dumps({'operations': [operation('1001', 'Example Farm LLC'),
                                                                   operation('1002', 'Sample Acres')], 'count': 2}))
    (tmp_path / 'late.txt').write_text('See ex-afo:1001 for details.')
    (tmp_path / 'keep.txt').write_text('See ex-afo:10010 for details.')
    assert p.enforce(tmp_path) > 0
    late = read(tmp_path, 'late.json')
    assert [o['operation_id'] for o in late['operations']] == ['ex-afo:1002'] and late['count'] == 1
    assert late['operations'][0] == operation('1002', 'Sample Acres')
    assert (tmp_path / 'late.txt').read_text() == ''
    assert (tmp_path / 'keep.txt').read_text() == 'See ex-afo:10010 for details.'
    log = capsys.readouterr().out
    assert 'request-op-1' in log and 'Example Farm' not in log and 'ex-afo:1001' not in log


def test_no_deletion_record_for_an_operation(tmp_path):
    p = RemovalList([request('record', 'ex-afo:1001'), request('record', 'ev-src:7', rid='request-ev-1')])
    write_export(tmp_path / 'out')
    p.publish(tmp_path / 'out')
    manifest = tmp_path / 'private' / 'deletions.json'
    p.save_deletions(manifest)
    keys = json.loads(manifest.read_text())
    assert keys and all('ex-afo' not in k for k in keys)
    assert any('ev-src' in k for k in keys)


# 7. Other shapes, nested copies and the last check


def ex_operation(key='1', name='Example Farm', **kw):
    return {'operation_id': f'ex:{key}', 'source_id': 'ex', 'source_key': key, 'name': name, **kw}


def registered(*entries):
    p = RemovalList(list(entries))
    p.register({'operations': [ex_operation('1'), ex_operation('2', 'Sample Acres')]})
    return p


def test_a_row_of_scalars_holding_a_removed_operation_goes_whole(tmp_path):
    p = registered(request('record', 'ex:1'))
    assert p.apply({'points': [['ex:1', 41, -93, 'Example Farm'], ['ex:2', 42, -94, 'Sample Acres']]}) == \
        {'points': [['ex:2', 42, -94, 'Sample Acres']]}
    (tmp_path / 'late.json').write_text(json.dumps({'points': [['ex:1', 41, -93, 'Example Farm']]}))
    assert p.enforce(tmp_path) > 0
    assert 'Example Farm' not in (tmp_path / 'late.json').read_text()


def test_a_source_key_inside_its_own_source_payload_is_removed(tmp_path):
    p = registered(request('record', 'ex:1'))
    payload = {'source_id': 'ex', 'detail': {'1': {'name': 'Example Farm'}, '2': {'name': 'Sample Acres'}},
               'points': [[41, -93, '1'], [42, -94, '2']]}
    assert p.apply(payload) == {'source_id': 'ex', 'detail': {'2': {'name': 'Sample Acres'}},
                                'points': [[42, -94, '2']]}
    # Another source's key 1 stays.
    other = {'source_id': 'other', 'detail': {'1': {'name': 'Example Farm'}}}
    assert p.apply(copy.deepcopy(other)) == other
    (tmp_path / 'late.json').write_text(json.dumps(payload))
    assert p.enforce(tmp_path) > 0
    assert 'Example Farm' not in (tmp_path / 'late.json').read_text()


def test_an_identifier_inside_a_longer_string_withdraws_its_record(tmp_path):
    p = registered(request('record', 'ex:1'))
    assert p.apply({'popups': [{'popup': 'See ex:1 at Example Farm'}, {'popup': 'See ex:10'}]}) == \
        {'popups': [{'popup': 'See ex:10'}]}
    (tmp_path / 'late.json').write_text(json.dumps({'popups': [{'popup': 'See ex:1 at Example Farm'}],
                                                    'link': '/?op=ex%3A1'}))
    assert p.enforce(tmp_path) > 0
    assert 'Example Farm' not in (tmp_path / 'late.json').read_text()
    assert 'ex%3A1' not in (tmp_path / 'late.json').read_text()


def test_a_key_holding_a_removed_identifier_is_a_hit(tmp_path):
    p = registered(request('record', 'ex:1'))
    (tmp_path / 'late.json').write_text(json.dumps({'by_link': {'/op/ex:1': {'name': 'Example Farm'}}}))
    assert p.enforce(tmp_path) > 0
    assert 'Example Farm' not in (tmp_path / 'late.json').read_text()


@pytest.mark.parametrize('name', ['ex:1.csv', 'ex~3A1.csv', 'ex%3A1.txt', 'ex:1.json'])
def test_a_file_named_for_a_removed_operation_is_retired(tmp_path, name):
    p = registered(request('record', 'ex:1'))
    (tmp_path / 'downloads').mkdir()
    (tmp_path / 'downloads' / name).write_text('name\nExample Farm\n')
    (tmp_path / 'downloads' / 'ex~3A10.csv').write_text('name\nOther\n')
    p.enforce(tmp_path)
    assert not (tmp_path / 'downloads' / name).exists()
    assert ('downloads/' + name) in p.retired_files
    assert (tmp_path / 'downloads' / 'ex~3A10.csv').read_text() == 'name\nOther\n'


def test_literal_text_record_request_reaches_the_same_shapes():
    p = RemovalList([request('record', 'Example Farm')])
    p.register({'operations': [ex_operation('1'), ex_operation('2', 'Sample Acres')]})
    assert 'ex:1' in p.removed_ids
    assert p.apply({'points': [['ex:1', 41, -93]], 'popup': {'text': 'See ex:1'},
                    'source': {'source_id': 'ex', 'detail': {'1': {'n': 'x'}}}}) == \
        {'points': [], 'source': {'source_id': 'ex', 'detail': {}}}


def test_operation_scope_never_selects_an_event_by_literal_text():
    p = RemovalList([request('record', 'Example Farm', {'operation_id': 'ex:1'})])
    p.register([{'event_id': 'ex:e', 'source_id': 'ex', 'source_record_id': 'e', 'name': 'Example Farm'},
                ex_operation('1'), ex_operation('2', 'Example Farm')])
    assert p.removed_ids == {'ex:1'}


def test_operation_scoped_field_text_never_redacts_an_event_of_the_same_source():
    p = RemovalList([request('field', 'address', {'operation_id': 'ex:1'})])
    p.register([ex_operation('1', address='1 Example Road')])
    event = {'event_id': 'ex:e', 'source_id': 'ex', 'narrative': 'Spill near 1 Example Road'}
    assert p.apply(copy.deepcopy(event)) == event
    # Unknown provenance in the same source is treated as it is for an event scope: the text goes.
    assert p.apply({'source_id': 'ex', 'note': 'At 1 Example Road'}) == {'source_id': 'ex', 'note': 'At [removed on request]'}
    assert p.apply({'note': 'At 1 Example Road'}) == {'note': 'At [removed on request]'}


def test_an_event_scope_never_selects_an_operation_by_literal_text():
    p = RemovalList([request('record', 'Example Farm', {'event_id': 'ex:e'})])
    p.register([ex_operation('1')])
    assert p.removed_ids == set()


def test_a_copy_inside_the_operation_record_belongs_to_the_operation():
    record = ex_operation('1', releases=[{'event_id': 'ev:7', 'label': 'Example Farm'}])
    p = RemovalList([request('field', 'name', {'operation_id': 'ex:1'})])
    p.register(record)
    out = p.apply(copy.deepcopy(record))
    assert 'name' not in out and out['releases'] == [{'event_id': 'ev:7', 'label': '[removed on request]'}]
    assert 'ev:7' not in p.removed_ids
    q = RemovalList([request('text', 'Example Farm', {'operation_id': 'ex:1'})])
    assert q.apply(copy.deepcopy(record))['releases'][0]['label'] == '[removed on request]'
    # It is the event's too for a request scoped to that event.
    r = RemovalList([request('text', 'Example Farm', {'event_id': 'ev:7'})])
    out = r.apply(copy.deepcopy(record))
    assert out['releases'][0]['label'] == '[removed on request]' and out['name'] == 'Example Farm'


def test_the_backstop_withdraws_the_operation_not_the_event_it_lists(tmp_path):
    p = RemovalList([request('field', 'name', {'operation_id': 'ex:1'})])
    p.register(ex_operation('1'))
    # The name is learned first and left out of the late copy, so only the nested label can be the hit.
    late_record = ex_operation('1', releases=[{'event_id': 'ev:7', 'label': 'Example Farm'}])
    del late_record['name']
    (tmp_path / 'late.json').write_text(json.dumps({'operations': [late_record]}))
    (tmp_path / 'events.json').write_text(json.dumps({'events': [{'event_id': 'ev:7', 'note': 'x'}]}))
    assert p.enforce(tmp_path) > 0
    assert 'ex:1' in p.removed_ids and 'ev:7' not in p.removed_ids
    assert read(tmp_path, 'late.json') == {'operations': []}
    assert read(tmp_path, 'events.json') == {'events': [{'event_id': 'ev:7', 'note': 'x'}]}


def test_an_empty_json_key_is_still_checked_against_text_requests(tmp_path):
    p = RemovalList([request('field', 'Example Farm', rid='request-op-1'),
                     request('text', 'Example Farm', rid='request-op-2')])
    (tmp_path / 'late.json').write_text(json.dumps({'operation_id': 'ex:1', 'Example Farm': None}))
    assert p.enforce(tmp_path) > 0
    assert 'Example Farm' not in (tmp_path / 'late.json').read_text()


def test_an_empty_json_value_of_a_named_field_is_still_a_hit(tmp_path):
    p = RemovalList([request('field', 'address', {'operation_id': 'ex:1'})])
    (tmp_path / 'late.json').write_text(json.dumps({'operation_id': 'ex:1', 'address': ''}))
    assert p.enforce(tmp_path) > 0


def test_an_empty_csv_cell_of_a_named_column_passes(tmp_path):
    p = RemovalList([request('field', 'address', {'operation_id': 'ex:1'})])
    (tmp_path / 'ops.csv').write_text('operation_id,address\nex:1,\nex:2,2 Sample Lane\n')
    assert p.enforce(tmp_path) == 0
    assert (tmp_path / 'ops.csv').read_text() == 'operation_id,address\nex:1,\nex:2,2 Sample Lane\n'


def test_an_empty_csv_cell_never_exempts_its_header_from_a_text_request(tmp_path):
    p = RemovalList([request('field', 'address', {'operation_id': 'orchard:1'}, rid='request-op-1'),
                     request('text', 'address', rid='request-op-2')])
    (tmp_path / 'ops.csv').write_text('operation_id,address\norchard:1,\n')
    assert p.enforce(tmp_path) > 0
    assert 'address' not in (tmp_path / 'ops.csv').read_text()


def test_backstop_withdrawal_reaches_a_second_file(tmp_path):
    p = RemovalList([request('field', 'address', {'operation_id': 'ex:1'})])
    (tmp_path / 'a.json').write_text(json.dumps({'operation_id': 'ex:1', 'address': '1 Example Road'}))
    (tmp_path / 'b.json').write_text(json.dumps({'operation_id': 'ex:1', 'popup': '1 Example Road'}))
    (tmp_path / 'c.json').write_text(json.dumps({'operation_id': 'ex:2', 'popup': 'Sample Acres'}))
    assert p.enforce(tmp_path) > 0
    assert 'ex:1' in p.removed_ids
    assert '1 Example Road' not in (tmp_path / 'b.json').read_text()
    assert read(tmp_path, 'c.json') == {'operation_id': 'ex:2', 'popup': 'Sample Acres'}


def test_backstop_withdrawal_of_a_nested_hit_reaches_a_second_file(tmp_path):
    p = RemovalList([request('text', 'Example Farm')])
    (tmp_path / 'a.json').write_text(json.dumps({'operation_id': 'ex:1', 'animals': [{'note': 'Example Farm'}]}))
    (tmp_path / 'b.json').write_text(json.dumps({'operations': [{'operation_id': 'ex:1', 'name': 'Other words'}]}))
    assert p.enforce(tmp_path) > 0
    assert 'ex:1' in p.removed_ids
    assert read(tmp_path, 'b.json') == {'operations': []}


def test_a_disagreeing_event_and_source_pair_is_accepted_and_reaches_no_event():
    # The rule as it stands for events: kept, and stated on the public page.
    p = RemovalList([request('record', 'ex:1', {'source_id': 'other', 'event_id': 'ex:1'})])
    assert p.removed_ids == set()


def test_unmapped_sources_may_be_any_iterable():
    payload = {'operations': [ex_operation('1', lat=41.0, lon=-93.0, norm={'status': 'in_force'}),
                              ex_operation('2', lat=42.0, lon=-94.0, norm={'status': 'in_force'})], 'count': 2}
    assert operation_counts(payload, unmapped_sources=iter(['ex']))['count_drawn'] == 0
    index = {'IA': {}}
    recount_operations({'IA': payload}, index, unmapped_sources=iter(['ex']))
    assert index['IA']['count_drawn'] == 0
    check_operation_counts({'IA': payload}, index, unmapped_sources=iter(['ex']))


# 8. The operations contract, exact identifiers, nested copies


def orchard(*entries):
    p = RemovalList(list(entries))
    p.register({'operations': [
        {'operation_id': 'orchard:1', 'source_id': 'orchard', 'source_key': '1', 'name': 'Clover'},
        {'operation_id': 'orchard:2', 'source_id': 'orchard', 'source_key': '2', 'name': 'Sorrel'}]})
    return p


CONTRACT_FAILURE = 'operations payload outside the published shape'


@pytest.mark.parametrize('name,payload', [
    ('operations/detail.json', {'IA': {'orchard': {'1': {'name': 'Clover', 'address': '44 Fiction Lane'}}}}),
    ('operations/points.json', {'IA': {'orchard': [['1', 41.5, -93.5]]}}),
    ('operations/ia.json', {'source_id': 'orchard', 'lookup': '1', 'name': 'Clover'}),
    ('operations/ia.json', {'source_id': 'orchard', 'rows': [[1, 41.5, -93.5]]}),
    ('operations/ia.json', {'state': 'IA', 'sources': [], 'count': 1,
                            'operations': [{'source_id': 'orchard', 'source_key': '1', 'name': 'Clover'}]}),
    ('operations/ia.json', {'state': 'IA', 'sources': [], 'count': 1,
                            'operations': [{'operation_id': 'orchard:1', 'source_id': 'orchard', 'source_key': '2'}]}),
    ('operations/ia.json', {'state': 'IA', 'sources': [], 'count': 1, 'operations': [
        {'operation_id': 'orchard:2', 'source_id': 'orchard', 'source_key': '2',
         'copy': {'source_key': '1', 'name': 'Clover'}}]}),
    ('operations/index.json', {'IA': {'count_drawn': 0, 'count_listed': 0, 'count_not_in_force': 0, 'sources': [],
                                      'operations': [['1', 41.5, -93.5]]}}),
    ('operations/ia.csv', None),
])
@pytest.mark.parametrize('kind,match', [('record', 'orchard:1'), ('record', 'Clover')])
def test_anything_outside_the_operations_contract_stops_the_export(tmp_path, name, payload, kind, match):
    p = orchard(request(kind, match))
    assert 'orchard:1' in p.removed_ids
    path = tmp_path / name
    path.parent.mkdir(parents=True)
    path.write_text('operation_id\norchard:2\n' if payload is None else json.dumps(payload))
    with pytest.raises(ValueError) as err:
        p.enforce(tmp_path)
    assert str(err.value) == CONTRACT_FAILURE


def test_the_contract_admits_the_state_file_and_the_index(tmp_path):
    p = orchard(request('record', 'orchard:1'))
    write_export(tmp_path)
    p.enforce(tmp_path)
    from export.operation_counts import check_operations_shape
    with pytest.raises(ValueError):
        check_operations_shape('operations/ia.json', {**state_payload(), 'extra': 1})
    check_operations_shape('operations/ia.json', state_payload())
    check_operations_shape('operations/index.json', index_payload())
    check_operations_shape('operations/ia.json', None)


@pytest.mark.parametrize('version', ['0123abcd', '9f8e7d6c5b4a', '0123456789abcdef'])
def test_the_index_may_carry_a_short_hexadecimal_detail_version(tmp_path, version):
    from export.operation_counts import check_operations_shape
    index = index_payload()
    index['IA'].update(box=[-93.6, 41.4, -93.4, 41.6], detail_version=version)
    check_operations_shape('operations/index.json', index)
    p = orchard(request('record', 'orchard:1'))
    write_export(tmp_path)
    (tmp_path / 'operations' / 'index.json').write_text(json.dumps(index))
    p.enforce(tmp_path)
    assert json.loads((tmp_path / 'operations' / 'index.json').read_text())['IA']['detail_version'] == version


@pytest.mark.parametrize('version', ['0123ABCD', '0123abc', '0123456789abcdef0', 'orchard:1', '0123abcd\n', '',
                                     12345678, None, ['0123abcd'], {'v': '0123abcd'}])
def test_any_other_detail_version_stops_the_export(tmp_path, version):
    from export.operation_counts import check_operations_shape
    index = index_payload()
    index['IA']['detail_version'] = version
    with pytest.raises(ValueError) as err:
        check_operations_shape('operations/index.json', index)
    assert str(err.value) == CONTRACT_FAILURE
    p = orchard(request('record', 'orchard:1'))
    write_export(tmp_path)
    (tmp_path / 'operations' / 'index.json').write_text(json.dumps(index))
    with pytest.raises(ValueError) as err:
        p.enforce(tmp_path)
    assert str(err.value) == CONTRACT_FAILURE


def test_detail_version_is_an_index_field_only():
    from export.operation_counts import check_operations_shape
    with pytest.raises(ValueError):
        check_operations_shape('operations/ia.json', {**state_payload(), 'detail_version': '0123abcd'})


def test_an_object_holding_a_removed_operation_id_goes_whole():
    p = orchard(request('record', 'orchard:1'))
    assert p.apply({'popup': {'id': 'orchard:1', 'name': 'Clover', 'lat': 41.5, 'lon': -93.5},
                    'other': {'id': 'orchard:2', 'name': 'Sorrel'}}) == {'other': {'id': 'orchard:2', 'name': 'Sorrel'}}
    # Also a record with an identity of its own: it is never left published without the identifier.
    assert p.apply({'events': [{'event_id': 'ev:1', 'farm': 'ORCHARD:1'}, {'event_id': 'ev:2'}]}) == \
        {'events': [{'event_id': 'ev:2'}]}


@pytest.mark.parametrize('payload', [{'link': 'orchard:1.json', 'name': 'Clover'},
                                     {'link': '/op/ORCHARD:1', 'name': 'Clover'},
                                     {'link': '/op/orchard%3a1', 'name': 'Clover'}])
def test_an_identifier_is_found_in_any_case_and_before_an_extension(tmp_path, payload):
    p = orchard(request('record', 'orchard:1'))
    assert p.apply(payload) is None
    assert p.apply({'link': 'orchard:12.json'}) == {'link': 'orchard:12.json'}
    (tmp_path / 'late.json').write_text(json.dumps(payload))
    assert p.enforce(tmp_path) > 0
    assert 'Clover' not in (tmp_path / 'late.json').read_text()


@pytest.mark.parametrize('name', ['orchard~3a1.csv', 'ORCHARD~3A1.csv', 'orchard:1.json.gz'])
def test_a_file_name_is_found_with_lower_case_escapes(tmp_path, name):
    p = orchard(request('record', 'orchard:1'))
    (tmp_path / 'downloads').mkdir()
    (tmp_path / 'downloads' / name).write_text('name\nClover\n')
    (tmp_path / 'downloads' / 'orchard~3a12.csv').write_text('name\nOther\n')
    p.enforce(tmp_path)
    assert not (tmp_path / 'downloads' / name).exists()
    assert (tmp_path / 'downloads' / 'orchard~3a12.csv').exists()


def test_a_list_holding_a_removed_operation_id_goes_whole():
    p = orchard(request('record', 'orchard:1'))
    assert p.apply({'points': [['orchard:1', 'geo:41.5,-93.5'], ['orchard:2', 'geo:42.5,-94.5']]}) == \
        {'points': [['orchard:2', 'geo:42.5,-94.5']]}
    assert p.apply({'keep': 1, 'ids': ['orchard:1', 'orchard:2']}) == {'keep': 1}
    # A list of event identifiers still loses only the removed event.
    q = RemovalList([request('record', 'ev:7')])
    assert q.apply({'releases': ['ev:7', 'ev:8']}) == {'releases': ['ev:8']}


def test_a_nested_object_repeating_its_source_belongs_to_the_operation():
    record = {'operation_id': 'orchard:1', 'source_id': 'orchard',
              'nested': {'source_id': 'orchard', 'address': '44 Fiction Lane'}}
    p = RemovalList([request('field', 'address', {'operation_id': 'orchard:1'})])
    p.register(record)
    assert p.apply(copy.deepcopy(record))['nested'] == {'source_id': 'orchard'}
    other = {**record, 'operation_id': 'orchard:2'}
    q = RemovalList([request('text', 'Fiction', {'operation_id': 'orchard:1'})])
    assert q.apply(copy.deepcopy(other)) == other


def test_an_event_scoped_hit_inside_an_operation_withdraws_the_nested_object_only(tmp_path):
    p = RemovalList([request('text', 'Clover', {'event_id': 'events:e'})])
    (tmp_path / 'a.json').write_text(json.dumps(
        {'operation_id': 'orchard:1', 'releases': [{'event_id': 'events:e', 'label': 'Clover'}]}))
    (tmp_path / 'b.json').write_text(json.dumps({'operation_id': 'orchard:1', 'name': 'Sorrel'}))
    assert p.enforce(tmp_path) > 0
    assert 'orchard:1' not in p.removed_ids
    assert read(tmp_path, 'a.json') == {'operation_id': 'orchard:1', 'releases': []}
    assert read(tmp_path, 'b.json') == {'operation_id': 'orchard:1', 'name': 'Sorrel'}


# Behaviour that must not change. These tests also pass on the code before operations were known to the
# removal list: they pin what operation records inherit from the existing rules (text requests, unscoped field
# requests, the scalar filter on lists of event identifiers, the input inventory, the backstop on text), so a later
# change to operations cannot alter them unseen.


def test_an_unrequested_operation_payload_is_unchanged(tmp_path):
    p = RemovalList([request('record', 'ex-afo:9999')])
    payload = state_payload()
    assert p.apply(copy.deepcopy(payload)) == payload


def test_record_request_for_an_event_never_selects_an_operation_that_lists_it():
    p = RemovalList([request('record', 'ev-src:7')])
    payload = state_payload()
    p.register(payload)
    assert p.removed_ids == {'ev-src:7'}
    out = p.apply(copy.deepcopy(payload))
    assert set(by_id(out)) == {'ex-afo:1001', 'ex-afo:1002', 'ex-afo:1003'}


def test_text_request_reaches_an_operation_name():
    p = RemovalList([request('text', 'Example Farm')])
    out = p.apply(copy.deepcopy(state_payload()))
    assert by_id(out)['ex-afo:1001']['name_as_written'] == '[removed on request] LLC'
    assert by_id(out)['ex-afo:1003']['name_as_written'] == 'Example Feeders'
    assert by_id(out)['ex-afo:1002'] == by_id(state_payload())['ex-afo:1002']


def test_unscoped_field_request_behaves_as_before():
    p = RemovalList([request('field', 'address_as_written')])
    payload = state_payload()
    p.register(payload)
    out = p.apply(copy.deepcopy(payload))
    assert all('address_as_written' not in o for o in out['operations'])
    # Unscoped, lat names lat alone, as for any record.
    q = RemovalList([request('field', 'lat')])
    out = q.apply(copy.deepcopy(state_payload()))
    assert all('lat' not in o and 'lon' in o for o in out['operations'])


def test_a_removed_event_leaves_every_operation_releases_list(tmp_path):
    p = RemovalList([request('record', 'ev-src:7')])
    write_export(tmp_path)
    p.publish(tmp_path)
    out = read(tmp_path, 'operations/ia.json')
    assert by_id(out)['ex-afo:1001']['releases'] == []
    assert by_id(out)['ex-afo:1002']['releases'] == ['ev-src:8']
    for oid, record in by_id(out).items():
        assert {k: v for k, v in record.items() if k != 'releases'} == \
            {k: v for k, v in by_id(state_payload())[oid].items() if k != 'releases'}
    assert out['count'] == 3
    assert p.enforce(tmp_path) == 0


def test_the_release_filter_is_the_scalar_branch():
    p = RemovalList([request('record', 'ev-src:7')])
    assert p.apply(['ev-src:7', 'ev-src:70', 'ev-src:8']) == ['ev-src:70', 'ev-src:8']


def test_the_input_inventory_walks_data_build():
    import inspect
    from build import removal_inputs
    source = inspect.getsource(removal_inputs.publication_inputs)
    assert "DATA_DIR.rglob('*')" in source
    assert "{'private', 'raw', '.git'}" in source


def test_backstop_withdraws_an_operation_whose_name_still_holds_requested_text(tmp_path):
    p = RemovalList([request('text', 'Example Farm')])
    (tmp_path / 'late.json').write_text(json.dumps(state_payload()))
    assert p.enforce(tmp_path) > 0
    out = read(tmp_path, 'late.json')
    assert 'Example Farm' not in json.dumps(out)
    assert by_id(out)['ex-afo:1002'] == by_id(state_payload())['ex-afo:1002']


def test_the_count_check_rejects_a_drawn_mark_the_rule_does_not_give():
    op = {**operation('1001', 'Example Farm LLC', status='not_stated'), 'drawn': True}
    payload = {'state': 'IA', 'sources': [], 'count': 1, 'operations': [op]}
    index = {'IA': {'count_drawn': 0, 'count_listed': 1, 'count_not_in_force': 0, 'count_epa_unpermitted': 0,
                    'sources': []}}
    with pytest.raises(ValueError):
        check_operation_counts({'IA': payload}, index)                    # no list of current permits named
    check_operation_counts({'IA': payload}, {'IA': {**index['IA'], 'count_drawn': 1}}, current_sources=['ex-afo'])
    op['drawn'] = False
    check_operation_counts({'IA': payload}, index)


@pytest.mark.parametrize('line,ok', [
    ({'source_id': 'ex-afo', 'last_good': {'read_at': '2026-12-22T07:41:00Z'}, 'held': None}, True),
    ({'source_id': 'ex-afo', 'last_good': None, 'held': {'read_at': '2026-12-29T07:41:00Z'}}, True),
    ({'source_id': 'ex-afo', 'last_good': {'read_at': '2026-12-22T07:41:00Z', 'count': 919}}, False),
    ({'source_id': 'ex-afo', 'held': {'read_at': '2026-12-29T07:41:00Z', 'count': 2}}, False),
    ({'source_id': 'ex-afo', 'last_good': 919}, False),
])
def test_a_source_lines_last_good_and_held_carry_a_time_only(tmp_path, line, ok):
    from export.operation_counts import check_operations_shape
    index = index_payload()
    index['IA']['sources'] = [line]
    state = {**state_payload(), 'sources': [line]}
    for name, payload in (('operations/index.json', index), ('operations/ia.json', state)):
        if ok:
            check_operations_shape(name, payload)
        else:
            with pytest.raises(ValueError) as err:
                check_operations_shape(name, payload)
            assert str(err.value) == CONTRACT_FAILURE
    p = orchard(request('record', 'orchard:1'))
    write_export(tmp_path)
    (tmp_path / 'operations' / 'index.json').write_text(json.dumps(index))
    if ok:
        p.enforce(tmp_path)
    else:
        with pytest.raises(ValueError):
            p.enforce(tmp_path)
