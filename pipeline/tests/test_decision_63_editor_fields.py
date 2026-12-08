"""Decision 63 for Connecticut DEEP's reporting archives, South Carolina DES's three layers and San Diego County's beach
app (declarations reviewed 2026-12-07 from each source's field list and value shapes, no values copied).

Decision 63 leaves out of Record details only a member of the public's contact (raw_fields.reporter_contact) and a
customer identifier (raw_fields.customer_identifier). None of these sources' fields is either:
- Connecticut's archives: USER_NAME ("Submitted By"), EMAIL and PHONE_NUMBER are the reporting utility's own submitter
  (DEEP: the reports "are inputted by the reporters for each municipality"; nearly every row filed from a utility's
  named account); Creator and Editor are those named utility accounts and DEEP's own.
- South Carolina: the swim layer's Contact and Phone are DES's regional contact and office line; the bloom layer's
  Creator and Editor are its editor tracking in DES's own organisation; the beach and swim layers serve no Creator or
  Editor at all.
- San Diego County: CreatedBy and UpdatedBy are the app's integer audit columns (0 on every current row).
So each declaration is empty and Record details shows these fields; the downloads keep them as always.

Placeholders here are plain words: no e-mail- or phone-shaped string (the merge's privacy scan)."""
import json
from pathlib import Path

import pytest
import yaml

from test_decision_63_declarations import resolves, shown

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).resolve().parent / "fixtures"
FETCHED = "2026-12-07T19:00:00Z"
SUBMITTER, ADDRESS, LINE = "Example Submitter", "submitter at example utility", "example office line"
ACCOUNT, CONTACT = "Example_utility_account", "Example Regional Contact"

CT = ("ct-deep-agol-bypass-reporting-archive", "ct-deep-agol-cso-reporting-archive")
SC = ("sc-des-beach-monitoring", "sc-des-freshwater-swim-advisories", "sc-des-hab")
SD = "ca-sdcounty-beachinfo"
SD_PATHS = [f"row.{ent}.{k}" for ent in ("Event", "Site", "Event_Affected_Sites") for k in ("CreatedBy", "UpdatedBy")]


def raw_fields(sid: str) -> dict:
    return yaml.safe_load((ROOT / "data/sources" / f"{sid}.yaml").read_text())["raw_fields"]


def field_list(sid: str) -> dict:
    return json.loads((FIX / "field-lists" / f"{sid}.json").read_text())


def page(feed: str, registry_ids, records: list[dict]) -> str:
    """Record details as the site builds it: the feed's declared keys (export/build.feed_raw_fields over its registry
    rows) left out of each record's raw."""
    from export import build as X
    registry = {rid: yaml.safe_load((ROOT / "data/sources" / f"{rid}.yaml").read_text()) for rid in registry_ids}
    fields = X.feed_raw_fields(feed, {"registry_ids": list(registry_ids)}, registry)
    paths = set(fields["reporter_contact"]) | set(fields["customer_identifier"])
    assert not paths
    return json.dumps([shown(r["raw"], paths) for r in records])


@pytest.mark.parametrize("sid", [*CT, *SC, SD])
def test_each_declaration_is_empty(sid):
    f = raw_fields(sid)
    assert f["reporter_contact"] == [] and f["customer_identifier"] == []


@pytest.mark.parametrize("sid", CT)
def test_the_connecticut_layers_name_the_submitter_and_carry_no_edit_tracking(sid):
    fl = field_list(sid)
    alias = {f["name"]: f["alias"] for f in fl["fields"]}
    assert alias["USER_NAME"] == "Submitted By" and alias["EMAIL"] == "Email" and alias["PHONE_NUMBER"] == "Phone Number"
    assert {"Creator", "Editor", "UTILITY_NAME"} <= set(alias) and fl["editFieldsInfo"] is None


def test_the_south_carolina_layers_fields():
    beach, swim, hab = (field_list(s) for s in SC)
    names = lambda fl: {f["name"] for f in fl["fields"]}
    assert names(beach) == {"OBJECTID", "STAT", "HUC_12", "COUNTY", "ADVISORY", "GlobalID", "Shape"}
    assert names(swim) == {"OBJECTID", "Name", "Phone", "Station", "Contact", "Shape", "PicURL", "PicNAME"}
    assert beach["editFieldsInfo"] is None and swim["editFieldsInfo"] is None
    assert hab["editFieldsInfo"]["creatorField"] == "Creator" and hab["editFieldsInfo"]["editorField"] == "Editor"


@pytest.mark.parametrize("layer", ["bypass", "cso"])
def test_connecticut_submitter_and_accounts_reach_raw_and_are_shown(layer):
    from ingest import ct_deep_archive as C
    a = {"OBJECTID": 7, "USER_NAME": SUBMITTER, "EMAIL": ADDRESS, "PHONE_NUMBER": LINE, "Creator": ACCOUNT,
         "Editor": ACCOUNT, "RECEIVING_WATER_BODY": "Example Brook"}
    a.update({"UTILITY_NAME": "Example WPCA", "START_DATETIME": 1561982400000} if layer == "bypass" else
             {"UTILITY_LABEL": "Example WPCA", "START_FLOW_DATETIME": 1561982400000})
    rec = C.normalise(layer, {"attributes": a, "geometry": {"x": -72.912345, "y": 41.312345}}, FETCHED)
    assert all(rec["raw"][k] == a[k] for k in ("USER_NAME", "EMAIL", "PHONE_NUMBER", "Creator", "Editor"))
    shown_page = page(C.SOURCE_ID, CT, [rec])
    for v in (SUBMITTER, ADDRESS, LINE, ACCOUNT):
        assert v in shown_page


def test_south_carolina_regional_contact_is_shown():
    from ingest import sc_des_advisories as A
    f = [{"attributes": {"OBJECTID": 1, "Station": "R1-012", "Name": "Example Landing", "Contact": CONTACT,
                         "Phone": LINE}, "geometry": {"x": -81.051234, "y": 33.991234}}]
    recs = A.swim_records(f, {}, FETCHED)[0]
    assert recs[0]["raw"]["Contact"] == CONTACT and recs[0]["raw"]["Phone"] == LINE
    shown_page = page(A.SWIM_ID, ["sc-des-freshwater-swim-advisories"], recs)
    assert CONTACT in shown_page and LINE in shown_page


def test_south_carolina_bloom_editor_accounts_are_shown():
    import test_ingest_sc as TS
    from ingest import sc_des_advisories as A
    feat = TS._feat("gx", -81.101, 34.101)
    feat["attributes"].update(Creator=ACCOUNT, Editor=ACCOUNT)
    recs = A.hab_records([feat], [], {}, FETCHED)[0]
    assert recs and all(r["raw"]["Creator"] == r["raw"]["Editor"] == ACCOUNT for r in recs)
    assert ACCOUNT in page("sc-des-hab", ["sc-des-hab"], recs)


def test_san_diego_audit_columns_reach_raw_row_and_are_shown():
    from ingest import ca_sd_beaches as S
    d = json.loads((FIX / "ca_county_beaches" / "sd_notifications.json").read_text())
    rows = d["rows"]
    for row in rows:
        for ent in ("Event", "Site", "Event_Affected_Sites"):
            row.setdefault(ent, {}).update(CreatedBy=0, UpdatedBy=0)       # the anonymous screen call's values
    recs = S.build(rows, FETCHED, d["updated_at"], [])
    assert recs
    shown_raws = json.loads(page(S.SOURCE_ID, [SD], recs))
    for p in SD_PATHS:
        assert all(resolves(raw, p) for raw in shown_raws), p
