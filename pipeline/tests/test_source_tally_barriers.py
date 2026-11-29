"""A barrier inside a collected feed (documents it lists but cannot read) reaches out/sources.json and the source tally."""
import json

from export.build import public_feed_meta
from test_source_tally import NOW, T, make_project, sections

BARRIER = {'barrier': 'scanned image, no text layer', 'documents': 17,
           'note': "17 notices on the city's CSO activity page are scanned images with no text layer."}


def test_public_feed_meta_keeps_the_barriers():
    meta = {'barriers': [BARRIER], 'scanned_notices': [{'url': 'https://example.org/1'}], 'errors': {}}
    assert public_feed_meta(meta) == {'barriers': [BARRIER]}


def test_tally_lists_a_collected_feeds_barrier(tmp_path):
    root = tmp_path / 'proj'
    obl = make_project(root)
    sources = json.loads((root / 'out/sources.json').read_text())
    sources['feeds'][0]['meta'] = {'barriers': [BARRIER]}
    (root / 'out/sources.json').write_text(json.dumps(sources))
    assert T.main(['--root', str(root), '--now', NOW, '--obl-dir', str(obl)]) == 0
    ma = sections((root / 'docs/source-tally.md').read_text())['MA']
    assert ('Barriers inside collected feeds:\n- Feed A name: scanned image, no text layer (17 documents): '
            "17 notices on the city's CSO activity page are scanned images with no text layer.") in ma
    ct = sections((root / 'docs/source-tally.md').read_text())['CT']
    assert 'Barriers inside collected feeds' not in ct
