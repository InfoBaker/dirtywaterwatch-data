from build.status import find_duplicates
from test_oh_cso_links import row
from ingest.oh_cso_history import NE_ID

def test_shared_status_uses_conservative_oh_links():
    city=row('city',NE_ID)
    assert find_duplicates([city,row('epa','echo-sewer-overflow')])=={'epa':'city'}
    assert find_duplicates([city,row('epa','echo-sewer-overflow',outfall=None)])=={}

def test_other_permits_keep_existing_linker_when_only_lakewood_is_present():
    from ingest.oh_cso_history import LW_ID
    lakewood=row('lakewood',LW_ID,permit='OH0026018')
    state=row('state','oh-other-notice')
    echo=row('epa','echo-sewer-overflow')
    assert find_duplicates([lakewood,state,echo])=={'epa':'state'}
