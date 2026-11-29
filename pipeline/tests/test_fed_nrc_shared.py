"""Requires W/shared-files.patch; run in the integration copy."""
from test_fed_nrc import record, target, N

def test_shared_detail_integration():
    from export.detail import detail_of, links_of
    a=record(); t=target(); N.link_records([a],[t])
    assert detail_of(a)['cause']=='OTHER'
    assert detail_of(a)['town']=='Example City'
    assert links_of([a,t])['local:one']['later_volume']['volume_gal']==15000000
