"""Decision 63 (owner, 2026-11-25, "Yes, downloads only"): reporters' contact fields and customer identifiers stay in
the downloads, and the report page's Record details leaves out exactly the raw keys each source declares in
raw_fields.reporter_contact or raw_fields.customer_identifier (data/sources/<id>.yaml). The site (site/src/lib/
record-fields.ts, filterRecordRaw) matches a declared key as an exact, case-sensitive dotted path from the record's raw,
through nested objects, with arrays passed through (no "[]" in a path): the generic ArcGIS and Socrata reader keeps the
source's row in raw.row, so its keys are "row.<field>".

Each widened reader's declaration is pinned here, each declared key is checked against the layer's own field list
(fixtures/field-lists, read from the layer's ?f=json metadata: names, aliases and types only, no values) or the reader's
fixture, and each is shown to reach a record the reader builds, where the site's rule leaves it out and keeps the rest.
A responsible party, permittee, facility owner or operator is not a reporter and is not declared."""
import json
from pathlib import Path

import pytest
import yaml

from ingest.generic import runner as R

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).resolve().parent / "fixtures"
FETCHED = "2026-11-07T13:00:00Z"
NAME, PHONE, EMAIL, ACCOUNT = "Jane Doe", "555-123-4567", "jdoe@example.com", "jdoe_example"

# source id -> (reporter_contact, customer_identifier), exactly as declared
DECLARED = {
    # staff fields (the DEQ staff member who entered a row, the layers' Creator and Editor accounts, ArcGIS editor
    # tracking) are not a reporter's: shown in Record details (review 2026-12-07, re-read P1; review of
    # fix/d57-cached-markers: Tennessee's Creator is empty for a public report or a TDEC staff account, North
    # Carolina's one DWR team account, Washington's an Ecology staff account, NEORSD's district accounts)
    "tn-tdec-hab-advisory-status": (["row.first_name", "row.last_name", "row.phone_number", "row.e_mail_address"], []),
    "id-deq-cyanohab-risk-table": ([], []),
    "or-oha-hab-advisories": ([], []),
    "nc-dwr-sso-2026": (["submitter_name", "submitter", "submitter_id", "reporter", "reporter_id"], []),
    "tx-tceq-sso-opendata": ([], ["row.customer_number"]),
    "wa-ecology-sewage-spills": ([], []),
    "oh-neorsd-cso-notification-map": ([], []),
    # the account that sent a public report (research/nc); DWR's Editor is shown
    "nc-fish-kill-algal-bloom": (["Creator"], []),
    "mt-deq-hab-map": ([], []),     # the public layer serves no reporter's name, phone or e-mail
}
# the saved field list a source's declared keys are read from (fixtures/field-lists/<name>.json)
FIELD_LIST = {"tn-tdec-hab-advisory-status": "tn-tdec-hab-advisory-status",
              "id-deq-cyanohab-risk-table": "id-dhw-recreational-advisories",
              "or-oha-hab-advisories": "or-oha-hab-advisories", "nc-dwr-sso-2026": "nc-dwr-sso-2026",
              "mt-deq-hab-map": "mt-deq-hab-map"}


def declared(sid: str) -> tuple[list, list]:
    f = yaml.safe_load((ROOT / "data/sources" / f"{sid}.yaml").read_text())["raw_fields"]
    return f["reporter_contact"], f["customer_identifier"]


def field_names(name: str) -> set[str]:
    return {f["name"] for f in json.loads((FIX / "field-lists" / f"{name}.json").read_text())["fields"]}


def resolves(raw, path: str) -> bool:
    """The site's path rule: dotted keys from raw, arrays passed through."""
    head, _, rest = path.partition(".")
    if isinstance(raw, list):
        return any(resolves(v, path) for v in raw)
    if not isinstance(raw, dict) or head not in raw:
        return False
    return True if not rest else resolves(raw[head], rest)


def shown(raw, paths: set[str], prefix: str = ""):
    """filterRecordRaw's view: the declared paths left out, everything else kept."""
    if isinstance(raw, list):
        return [shown(v, paths, prefix) for v in raw]
    if not isinstance(raw, dict):
        return raw
    return {k: shown(v, paths, f"{prefix}.{k}" if prefix else k) for k, v in raw.items()
            if (f"{prefix}.{k}" if prefix else k) not in paths}


@pytest.mark.parametrize("sid", sorted(DECLARED))
def test_each_widened_reader_declares_exactly_these_keys(sid):
    assert declared(sid) == DECLARED[sid]
    for key in sum(DECLARED[sid], []):
        assert "[]" not in key and key == key.strip()


@pytest.mark.parametrize("sid", sorted(FIELD_LIST))
def test_declared_keys_are_fields_of_the_layer(sid):
    names = field_names(FIELD_LIST[sid])
    for key in sum(declared(sid), []):
        assert key.rsplit(".", 1)[-1] in names, (sid, key)


def test_the_montana_layer_serves_no_contact_field_and_the_others_carry_theirs():
    mt = field_names("mt-deq-hab-map")
    contact = {"first_name", "last_name", "phone_number", "e_mail_address", "email", "Email", "phone", "Phone",
               "reporter", "reporter_name", "reporter_email", "reporter_phone", "Creator", "Editor", "created_user",
               "last_edited_user", "contact", "Contact"}
    assert not mt & contact
    assert {"first_name", "last_name", "phone_number", "e_mail_address"} <= field_names("tn-tdec-hab-advisory-status")
    assert {"Name", "Email", "ContactInfo"} <= field_names("id-dhw-recreational-advisories")


def test_fixture_rows_carry_tx_declared_key_and_the_wa_and_neorsd_editor_fields():
    tx = [r for page in json.loads((FIX / "tx_tceq_sso.json").read_text())["pages"] for r in page]
    assert tx and all("customer_number" in r for r in tx)
    wa = json.loads((FIX / "wa_ecology_spills.json").read_text())
    rows = [f["attributes"] for f in (wa["features"] if isinstance(wa, dict) else wa)]
    assert any({"created_user", "last_edited_user"} <= set(r) for r in rows)
    oh = json.loads((FIX / "oh_neorsd_layer4.json").read_text())
    assert any({"CREATED_USER", "LAST_EDITED_USER"} <= set(f["attributes"]) for f in oh["features"])


# ---------------------------------------------------------------- the declared keys reach the records the readers build

def check(sid: str, records: list[dict], values: list[str]):
    """Every declared key is in some record's raw; the site's rule leaves each out and no declared value shows."""
    paths = set(sum(declared(sid), []))
    raws = [r["raw"] for r in records]
    assert raws
    for p in paths:
        assert any(resolves(raw, p) for raw in raws), (sid, p)
    page = json.dumps([shown(raw, paths) for raw in raws])
    for v in values:
        assert v in json.dumps(raws) and v not in page, (sid, v)
    return page


def test_tennessee_bloom_reports_reporter_fields_reach_raw_row_and_leave_record_details():
    _, block = R.load_source("tn-tdec-hab-advisory-status")
    rows = [{"objectid": 1, "name_of_the_waterbody": "Example Lake", "HAB_Status_date": "2026-07-01",
             "hab_confirmed": "Yes", "advisory_issued": "Precautionary Advisory", "private_property": "Yes",
             "first_name": "Jane", "last_name": "Doe", "phone_number": PHONE, "e_mail_address": EMAIL,
             "Creator": ACCOUNT, "Editor": ACCOUNT, "comments": "a green scum by the dock", "_x": -86.781234,
             "_y": 36.161234}]
    recs = R.build("tn-tdec-hab-advisory-status", block, rows, FETCHED, (), None)[0]
    page = check("tn-tdec-hab-advisory-status", recs, [PHONE, EMAIL])
    assert "Example Lake" in page and "a green scum by the dock" in page
    assert ACCOUNT in page                                     # TDEC's Survey123 account fields: shown


def test_idaho_dhw_staff_fields_reach_dhw_layer_row_and_are_shown():
    import test_ingest_id as TI
    from ingest import id_deq_cyanohab as H
    doc = json.loads((TI.FIX / "dhw-layer.json").read_text())
    for f in doc["features"]:
        f["attributes"].update(Name=NAME, Email=EMAIL, Creator=ACCOUNT, Editor=ACCOUNT, ContactInfo="habs@example.gov")
    _, recs = TI.run({}, H.parse_table(TI.page()), TI.T0, H.parse_layer(doc))
    placed = [r for r in recs.values() if "dhw_layer_row" in r["raw"]]
    page = check("id-deq-cyanohab-risk-table", placed, [])
    for v in (NAME, EMAIL, ACCOUNT, "habs@example.gov"):     # DEQ's staff and the agency mailbox: shown
        assert v in page


def test_idaho_dhw_listings_carry_the_same_row():
    import test_ingest_id as TI
    from ingest import id_deq_cyanohab as H
    doc = json.loads((TI.FIX / "dhw-layer-issue.json").read_text())
    for f in doc["features"]:
        f["attributes"].update(Name=NAME, Email=EMAIL, Creator=ACCOUNT, Editor=ACCOUNT)
    state = H.update({}, H.parse_table(TI.page()), TI.T0, H.parse_layer(doc), issues=H.parse_issues(doc))
    listings = H.dhw_records(state)
    if not listings:
        pytest.skip("the fixture holds no DHW listing shown on the map")
    page = check("id-deq-cyanohab-risk-table", listings, [])
    assert NAME in page and EMAIL in page and ACCOUNT in page


def test_oregon_bloom_advisories_staff_accounts_are_shown():
    import test_ingest_or as TO
    _, block = R.load_source("or-oha-hab-advisories")
    rows = R.platform("arcgis").parse(block, (TO.FIX / "or_oha" / "hab.json").read_bytes())
    for r in rows:
        r.update(Creator=ACCOUNT, Editor=ACCOUNT)
    recs = R.build("or-oha-hab-advisories", block, rows, FETCHED, (), None)[0]
    assert ACCOUNT in check("or-oha-hab-advisories", recs, [])


def test_north_carolina_survey_accounts_and_submitters_leave_record_details(tmp_path):
    import test_nc_dwr_sso_survey123 as TN
    from ingest import nc_dwr_sso as S
    doc = json.loads((FIX / "nc_dwr_sso_survey123.json").read_text())
    for page in doc["pages"]:
        for f in page["features"]:
            f["attributes"].update(submitter_name=NAME, submitter=NAME, submitter_id="B-1", reporter=NAME,
                                   reporter_id="B-2", Creator=ACCOUNT, Editor=ACCOUNT)
    path = tmp_path / "nc_rows.json"
    path.write_text(json.dumps(doc))
    rows = S._load_file(str(path))
    recs, _ = S.build(rows, TN.FETCHED, [], TN.PERMITS, None)
    assert ACCOUNT in check("nc-dwr-sso-2026", recs, [NAME])     # DWR's team account: shown


def test_texas_customer_number_leaves_record_details():
    import test_ingest_tx as TX
    recs, _ = TX.tceq()
    rows = [r for page in json.loads((FIX / "tx_tceq_sso.json").read_text())["pages"] for r in page]
    check("tx-tceq-sso-opendata", list(recs.values()), sorted({r["customer_number"] for r in rows}))


def test_washington_editor_accounts_are_shown():
    import test_ingest_wa as TW
    recs, _ = TW.eco()
    assert "staff.member@ECY.WA.GOV" in check("wa-ecology-sewage-spills", list(recs.values()), [])


def test_neorsd_editor_accounts_are_shown(tmp_path):
    import test_ingest_oh as TO
    from ingest import oh_neorsd_cso as NE
    recs, _ = NE.run(TO._neorsd_docs(), TO.NOW, tmp_path / "s.json")
    page = check("oh-neorsd-cso-notification-map", recs, [])
    assert "CREATED_USER" in page and "LAST_EDITED_USER" in page and "CSONUMBER" in page


def test_a_responsible_party_is_shown_and_only_reporters_are_declared():
    # decision 63 covers reporters' contact fields and customer identifiers; the party responsible for an overflow
    # (a utility, a permittee, a property owner) is shown in Record details like any other field
    import yaml
    from pathlib import Path
    src = Path(__file__).resolve().parents[2] / "data" / "sources"
    for sid in ("mi-egle-mienviro-cso-sso-list", "sc-des-overflow-list"):
        declared = yaml.safe_load((src / f"{sid}.yaml").read_text())["raw_fields"]["reporter_contact"]
        assert "responsiblePartyName" not in declared, sid
    mi = yaml.safe_load((src / "mi-egle-mienviro-cso-sso-list.yaml").read_text())["raw_fields"]["reporter_contact"]
    assert mi == ["contactName", "contactPhone"]
