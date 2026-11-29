from ingest import oh_sso_annual as S
from export.detail import detail_of
from common import ROOT,read_json


def test_operator_sso_source_detail_and_caution_rule():
    row=S.normalize([{'date':'07/01/2025','site':'301','cause':'Debris in line'}],
                    {'id':'example','name':'Example utility'},'https://example.org/report.pdf','2026-11-28T23:00:00Z')[0]
    detail=detail_of(row)
    assert detail.get('cause')=='Debris in line'
    assert 'Dates' in detail.get('notes','')
    assert S.SOURCE_ID in read_json(ROOT/'data/rules.json',{})['unresolved']['day_start_caution']['sources']
