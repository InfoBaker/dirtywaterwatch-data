"""Decision 57 (owner, 2026-11-25), the readers the first pass left: points at the source's precision, fields the source
publishes requested and kept, the frozen SPRTK workbook read once more. Record ids are public addresses (/event/<id>/):
the digests below are of the fixture ids built by the parent commit 5ca3d99c, before these changes.
"""
import hashlib
import json

import pytest

import common
from ingest.generic import runner as R
from test_ny_sprtk_history import LM, Resp, Session, env, run_file  # noqa: F401  (env is a pytest fixture)

SOURCE_TEXT = "1234 Main St, call Jane Doe 555-123-4567 jdoe@example.com"
FETCHED = "2026-11-07T13:00:00Z"


def digest(recs) -> tuple[int, str]:
    ids = sorted(r["event_id"] for r in recs)
    return len(ids), hashlib.sha256("\n".join(ids).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- ids, pinned from the parent commit

def test_wyoming_idaho_north_carolina_michigan_and_montana_ids_are_the_parents():
    import test_ingest_id as TI
    import test_ingest_mi as TM
    import test_ingest_mt as TT
    import test_ingest_wy_deq_spills as TW
    import test_nc_dwr_sso_survey123 as TN
    from ingest import mt_deq_hab_map as MT
    assert digest(TW.built()[0].values()) == (16, "271f1d022be35693")
    assert digest(TI.first()[1].values()) == (7, "9ddc53275e07b9fe")
    assert digest(TN.records()[0].values()) == (18, "4dda2483c5e4655d")
    assert digest(TM.records()[0].values()) == (14, "d07bc751bf83f4e7")
    assert digest(MT.build(TT.two_rows(), TT.T0)[0]) == (2, "1cf4256ce7af6f9b")


def test_sprtk_ids_are_the_parents(env):  # noqa: F811
    assert digest(run_file(env)["records"]) == (26, "3a04c024e9931747")


# ---------------------------------------------------------------- the generic blocks with round_coords (KEY ONLY)

def generic(sid, rows):
    _, block = R.load_source(sid)
    return R.build(sid, block, rows, FETCHED, (), None)[0], block


UT_ROWS = [{"OBJECTID": i, "Id": f"I{i}", "Title_EventName": "Moab - Sanitary Sewer Overflow", "County": "Grand",
            "Date_Discovered": "07/01/2026", "Date_Discovered_For_Filter": 1782900000000, "ReportLink": "https://x",
            "Incident_summary": SOURCE_TEXT, "_x": -109.551234 + i / 1e6, "_y": 38.571234} for i in range(3)]
MN_ROWS = [{"OBJECTID": i, "GlobalID": "" if i == 2 else f"g{i}", "OverflowDate": 1782900000000,
            "FacilityType": "Manhole", "ReleaseAmount": "100", "_x": -92.101234 + i / 1e6, "_y": 46.781234}
           for i in range(3)]
IN_ROWS = [{"objectid": i, "advisory_level": "Advisory", "beach_name": "Example Beach", "waterbody": "Example Lake",
            "date_": "2026-07-01", "location_id": "ex1", "_x": -86.101234 + i / 1e6, "_y": 39.781234} for i in range(3)]
TN_ROWS = [{"objectid": i, "name_of_the_waterbody": "Example Lake", "HAB_Status_date": "2026-07-01",
            "hab_confirmed": "Yes", "advisory_issued": "Precautionary Advisory", "private_property": "No, private residence",
            "reporter_name": "Jane Doe", "reporter_phone": "555-123-4567", "_x": -86.781234, "_y": 36.161234 + i / 1e6}
           for i in range(3)]


@pytest.mark.parametrize("sid,rows,want", [
    ("ut-deq-environmental-incidents", UT_ROWS, (3, "75b4cc529c9bd0a6")),
    ("mn-wlssd-overflows", MN_ROWS, (3, "c66adc6b1f54817e")),
    ("in-idem-cyanobacteria", IN_ROWS, (3, "a460a493ded1ec69")),
    ("tn-tdec-hab-advisory-status", TN_ROWS, (3, "2c7b6635d17572ca")),
])
def test_a_round_coords_block_keeps_the_sources_point_and_its_ids(sid, rows, want):
    from ingest.identity_compat import key_row
    recs, block = generic(sid, rows)
    assert block["round_coords"] == 3 and digest(recs) == want
    for r in recs:
        row = r["raw"]["row"]
        assert (r["lat"], r["lon"]) == (row["_y"], row["_x"])                     # six decimals, as the source gives
        assert len(repr(r["lat"]).split(".")[1]) == 6
        assert key_row(row, block)["_y"] == round(row["_y"], 3)                  # the key row alone is rounded
    if sid == "ut-deq-environmental-incidents":
        assert recs[0]["raw"]["row"]["Incident_summary"] == SOURCE_TEXT
    if sid == "tn-tdec-hab-advisory-status":
        assert recs[0]["raw"]["row"]["reporter_phone"] == "555-123-4567" and recs[0]["lat"] is not None


# ---------------------------------------------------------------- New York SPRTK: read once more, ids unchanged

def test_an_older_readers_state_reads_the_workbook_again_once(env, monkeypatch):  # noqa: F811
    from ingest import ny_sprtk_history as M
    tmp, events, wb = env
    monkeypatch.setattr(M.requests, "Session", Session)
    content = wb.read_bytes()
    path = events / f"{M.SOURCE_ID}.json"

    def run(answers):
        Session.asked, Session.answers = [], list(answers)
        return M.main([])

    assert run([Resp(content=content, headers={"Last-Modified": LM})]) == 0
    first = json.loads(path.read_text())
    ids = sorted(r["event_id"] for r in first["records"])
    # a state and records written before decision 57: no read_version, narrative columns left out (raw._withheld)
    state = json.loads(M.STATE_FILE.read_text())
    assert state["read_version"] == M.READ_VERSION == 2
    state.pop("read_version")
    common.write_json(M.STATE_FILE, state)
    old = json.loads(path.read_text())
    for r in old["records"]:
        r["raw"]["_withheld"] = {"columns": ["discharge description"], "why": "before decision 57"}
        r["raw"].get("row", {}).pop("discharge description", None)
    common.write_json(path, old)
    # within the week: read again, without If-Modified-Since (no 304 can keep the old records)
    assert run([Resp(content=content, headers={"Last-Modified": LM})]) == 0 and Session.asked[0][1] == {}
    doc = json.loads(path.read_text())
    assert sorted(r["event_id"] for r in doc["records"]) == ids
    assert not any("_withheld" in r["raw"] for r in doc["records"])
    assert "Jane Roe repaired the pump." in json.dumps(doc)
    assert json.loads(M.STATE_FILE.read_text())["read_version"] == 2
    assert run([]) == 0 and Session.asked == []                     # then the weekly rule again


# ---------------------------------------------------------------- Tennessee: the operator's form point

def test_tdec_form_point_keeps_the_forms_precision():
    from ingest import tn_sewerof as T
    e = {"lat": 36.611016442329216, "lon": -87.46236352298837, "began_date": "2026-11-04", "began_time": "13:30",
         "doc_id": "{326dfcae-e68e-4853-b3bd-c06c4071d717}", "k": 1, "n": 1}
    row = T.table_entry(e, [])
    assert row[:2] == [36.611016442329216, -87.46236352298837]
    rec = {"source_record_id": "k", "started_at": "2026-11-04T00:00:00-06:00", "raw": {"county": None}}
    T.apply_entry(rec, row, [])
    assert (rec["lat"], rec["lon"]) == (36.611016442329216, -87.46236352298837)
    assert "rounded" not in T.POINT_BASIS and "decimals" not in json.dumps(rec)


# ---------------------------------------------------------------- Idaho: every field, DHW's exact point

def test_idaho_keeps_the_layer_row_and_dhws_point():
    import test_ingest_id as TI
    from ingest import id_deq_cyanohab as H
    doc = json.loads((TI.FIX / "dhw-layer.json").read_text())
    for f in doc["features"]:
        f["attributes"].update(Name="Jane Doe", Email="jdoe@example.com", ContactInfo="555-123-4567",
                               InternalNote=SOURCE_TEXT)
    lay = H.parse_layer(doc)
    state, recs = TI.run({}, H.parse_table(TI.page()), TI.T0, lay)
    placed = [r for r in recs.values() if r["lat"] is not None]
    assert placed and all("rounded" not in r["raw"]["point_basis"] for r in placed)
    row = placed[0]["raw"]["dhw_layer_row"]
    assert row["Email"] == "jdoe@example.com" and row["InternalNote"] == SOURCE_TEXT
    assert digest(recs.values()) == (7, "9ddc53275e07b9fe")


BEGAN = "2026-11-23T12:00:00Z"                     # the episode's first read
BEFORE, AFTER = 1795305600000, 1795478400000        # EditDate (epoch ms): 2026-11-22, 2026-11-24 (UTC)


def test_idaho_a_frozen_point_saved_at_three_decimals_takes_dhws_exact_point_for_the_same_marker():
    from ingest import id_deq_cyanohab as H
    exact = {"name": "Mann Lake", "lat": 46.371833293320734, "lon": -116.89123456, "objectid": 7,
             "row": {"objectid": 7, "EditDate": BEFORE}}
    old = {"name": "Mann Lake", "lat": 46.372, "lon": -116.891, "objectid": 7}
    assert H.sharpened(old, exact, None, BEGAN) == {**old, "lat": 46.371833293320734, "lon": -116.89123456}
    assert H.sharpened({**old, "lat": 46.38}, exact, None, BEGAN) is None   # a moved marker never rewrites a place
    assert H.sharpened(exact, exact, None, BEGAN) is None and H.sharpened(old, None, None, BEGAN) is None
    # a DHW listing's point has no objectid of its own: the listing's key carries it
    bare = {k: v for k, v in old.items() if k != "objectid"}
    assert H.sharpened(bare, exact, H._listing_oid("oid7:beach-closure"), BEGAN)["lat"] == 46.371833293320734


def test_idaho_another_or_an_edited_marker_in_the_same_cell_keeps_the_frozen_point():
    from ingest import id_deq_cyanohab as H
    old = {"name": "Mann Lake", "lat": 46.372, "lon": -116.891, "objectid": 7}
    near = {"name": "Mann Lake", "lat": 46.3721, "lon": -116.8909, "objectid": 9, "row": {"EditDate": BEFORE}}
    assert H.sharpened(old, near, None, BEGAN) is None                      # DHW replaced the marker (objectid 9)
    edited = {**near, "objectid": 7, "row": {"EditDate": AFTER}}
    assert H.sharpened(old, edited, None, BEGAN) is None                    # edited after the episode began: may have moved
    unknown = {k: v for k, v in old.items() if k != "objectid"}
    assert H.sharpened(unknown, {**near, "objectid": 7}, None, BEGAN) is None   # frozen before 2026-11-22: no identity
    assert H.sharpened(unknown, {**near, "objectid": 7}, H._listing_oid("mann-lake:other"), BEGAN) is None
    assert H.sharpened(old, {**near, "objectid": 7, "row": {}}, None, BEGAN) is None    # no edit date: not known


def test_idaho_update_sharpens_only_the_same_unedited_marker():
    import test_ingest_id as TI
    from ingest import id_deq_cyanohab as H
    doc = json.loads((TI.FIX / "dhw-layer.json").read_text())
    rows = H.parse_table(TI.page())
    for i, f in enumerate(doc["features"]):
        f["attributes"].update(objectid=i + 1, EditDate=BEFORE)
    state, _ = TI.run({}, rows, BEGAN, H.parse_layer(doc))
    eps = {sid: ep for sid, ep in state["episodes"].items() if ep.get("point")}
    assert eps
    exact = {sid: (ep["point"]["lat"], ep["point"]["lon"]) for sid, ep in eps.items()}
    for ep in eps.values():                                  # as saved before decision 57: three decimals
        ep["point"].update(lat=round(ep["point"]["lat"], 3), lon=round(ep["point"]["lon"], 3))
    frozen = json.loads(json.dumps(state))
    same, _ = TI.run(json.loads(json.dumps(frozen)), rows, TI.T2, H.parse_layer(doc))
    assert {sid: (same["episodes"][sid]["point"]["lat"], same["episodes"][sid]["point"]["lon"]) for sid in eps} == exact
    for f in doc["features"]:                                # every marker replaced (new objectid) or edited since
        f["attributes"]["objectid"] += 1000
    other, _ = TI.run(json.loads(json.dumps(frozen)), rows, TI.T2, H.parse_layer(doc))
    for f in doc["features"]:
        f["attributes"].update(objectid=f["attributes"]["objectid"] - 1000, EditDate=AFTER)
    edited, _ = TI.run(json.loads(json.dumps(frozen)), rows, TI.T2, H.parse_layer(doc))
    for st in (other, edited):
        assert {sid: st["episodes"][sid]["point"] for sid in eps} == {sid: frozen["episodes"][sid]["point"] for sid in eps}


def test_idaho_an_ended_episode_saved_at_three_decimals_is_sharpened_for_the_same_unedited_marker():
    # review 2026-12-07, re-read P1: an episode that ended before decision 57 keeps its place; its point takes DHW's
    # exact value only while the same unedited marker is on the map, as an open episode's does
    import test_ingest_id as TI
    from ingest import id_deq_cyanohab as H
    doc = json.loads((TI.FIX / "dhw-layer.json").read_text())
    rows = H.parse_table(TI.page())
    for i, f in enumerate(doc["features"]):
        f["attributes"].update(objectid=i + 1, EditDate=BEFORE)
    state, _ = TI.run({}, rows, BEGAN, H.parse_layer(doc))
    eps = {sid: ep for sid, ep in state["episodes"].items() if ep.get("point")}
    assert eps
    exact = {sid: (ep["point"]["lat"], ep["point"]["lon"]) for sid, ep in eps.items()}
    for ep in eps.values():                                  # saved before decision 57, and ended since
        ep["point"].update(lat=round(ep["point"]["lat"], 3), lon=round(ep["point"]["lon"], 3))
        ep.update(ended_at=TI.T0, end_basis="ended in an earlier read")
    frozen = json.loads(json.dumps(state))
    same, _ = TI.run(json.loads(json.dumps(frozen)), [], TI.T2, H.parse_layer(doc))
    assert {sid: (same["episodes"][sid]["point"]["lat"], same["episodes"][sid]["point"]["lon"]) for sid in eps} == exact
    assert all(same["episodes"][sid]["ended_at"] == TI.T0 for sid in eps)
    for f in doc["features"]:                                # edited since the episode began: may have moved
        f["attributes"]["EditDate"] = AFTER
    edited, _ = TI.run(json.loads(json.dumps(frozen)), [], TI.T2, H.parse_layer(doc))
    assert {sid: edited["episodes"][sid]["point"] for sid in eps} == {sid: frozen["episodes"][sid]["point"] for sid in eps}


# ---------------------------------------------------------------- South Carolina swim advisories

def test_sc_swim_point_basis_and_point():
    from ingest import sc_des_advisories as A
    f = [{"attributes": {"Station": "R1-012", "Name": "Example Landing", "Contact": "Jane Doe", "Phone": "555-123-4567"},
          "geometry": {"x": -81.051234, "y": 33.991234}}]
    recs = A.swim_records(f, {}, "2026-11-16T12:00:00Z")[0]
    assert (recs[0]["lat"], recs[0]["lon"]) == (33.991234, -81.051234)
    assert "rounded" not in recs[0]["raw"]["point_basis"] and recs[0]["raw"]["Phone"] == "555-123-4567"


# ---------------------------------------------------------------- Wyoming: the filer's words, the list's point

def test_wyoming_keeps_the_filers_substance_and_the_lists_own_values():
    import test_ingest_wy_deq_spills as TW
    from ingest import wy_deq_spills as W
    r = {**TW.by_code("101108-1051"), "SubstanceOther": "Raw sewage, " + SOURCE_TEXT}
    rec = W.build_record(r, "k", "x", TW.READ, None, TW.OPS)
    assert rec["raw"]["SubstanceOther"] == rec["material"] == "Raw sewage, " + SOURCE_TEXT
    assert "not reproduced" not in json.dumps(rec)
    # a point the plausibility check does not use keeps the list's own values in raw._as_filed
    far = {**TW.by_code("101108-1051"), "Latitude": "44.123456", "Longitude": "-104.123456", "County": "Teton"}
    rec = W.build_record(far, "k", "x", TW.READ, None, TW.OPS)
    assert rec["lat"] is None and rec["raw"]["_point_withheld"]
    assert rec["raw"]["_as_filed"]["Latitude"] == "44.123456" and rec["raw"]["_as_filed"]["Longitude"] == "-104.123456"


def test_wyoming_a_record_saved_with_the_substance_label_is_no_revision():
    import test_ingest_wy_deq_spills as TW
    from ingest import wy_deq_spills as W
    r = {**TW.by_code("101108-1051"), "SubstanceOther": "Raw sewage, call Jane Doe"}
    now = W.build_record(r, "k", "x", TW.READ, None, TW.OPS)
    prev = json.loads(json.dumps(now))
    prev["raw"]["SubstanceOther"] = W.substance_label("Raw sewage, call Jane Doe")     # as saved before 2026-11-25
    del prev["raw"][W.AS_FILED_MARK]                                                   # by a reader before this one
    assert "not reproduced" in prev["raw"]["SubstanceOther"]
    again = W.build_record(r, "k", "x", TW.READ, prev, TW.OPS)
    assert "_revisions" not in again["raw"] and again["raw"]["SubstanceOther"] == "Raw sewage, call Jane Doe"
    # the same label from other words, read against the label: still no revision (the label is all that was saved)
    other = W.build_record({**r, "SubstanceOther": "Raw sewage, call John Roe"}, "k", "x", TW.READ, prev, TW.OPS)
    assert "_revisions" not in other["raw"]
    changed = W.build_record({**r, "SubstanceOther": "Septage"}, "k", "x", TW.READ, prev, TW.OPS)
    assert changed["raw"]["_revisions"]
    # a record saved before 2026-11-25 whose label was None (no sewage word in the filer's words) is no revision either
    blank = json.loads(json.dumps(prev))
    blank["raw"]["SubstanceOther"] = W.substance_label("Leak from the holding pond liner")
    assert blank["raw"]["SubstanceOther"] is None
    pond = W.build_record({**r, "SubstanceOther": "Leak from the holding pond liner"}, "k", "x", TW.READ, blank, TW.OPS)
    assert "_revisions" not in pond["raw"]


def test_wyoming_two_records_saved_as_filed_compare_the_full_text():
    import test_ingest_wy_deq_spills as TW
    from ingest import wy_deq_spills as W
    r = {**TW.by_code("101108-1051"), "SubstanceOther": "Raw sewage, call Jane Doe"}
    prev = W.build_record(r, "k", "x", TW.READ, None, TW.OPS)
    assert prev["raw"][W.AS_FILED_MARK] is True
    again = W.build_record(r, "k", "x", TW.READ, json.loads(json.dumps(prev)), TW.OPS)
    assert "_revisions" not in again["raw"]
    changed = W.build_record({**r, "SubstanceOther": "Raw sewage, call John Roe"}, "k", "x", TW.READ,
                             json.loads(json.dumps(prev)), TW.OPS)
    assert W.substance_label("Raw sewage, call John Roe") == W.substance_label("Raw sewage, call Jane Doe")
    revs = changed["raw"]["_revisions"]
    assert len(revs) == 1 and revs[0]["SubstanceOther"] == "Raw sewage, call Jane Doe"
    assert changed["raw"]["SubstanceOther"] == "Raw sewage, call John Roe" and changed["event_id"] == prev["event_id"]


# ---------------------------------------------------------------- North Carolina: the owner and every field

def test_nc_history_keeps_an_individual_owner_and_links_every_field():
    import test_nc_dwr_sso_survey123 as TN
    from ingest import nc_dwr_sso as S
    a = {"OBJECTID": 7, "incident_number": "202300007", "start_date": 1771059600000, "permit_id": "WQCS00042",
         "facility_owner": "Jane Doe", "facility_name": "Example Mobile Home Park", "latitude": 35.781234,
         "longitude": -78.641234, "location": SOURCE_TEXT}
    r = S.hist_record(a, TN.FETCHED, "202300007", TN.PERMITS, None)
    assert r["raw"]["facility_owner"] == "Jane Doe" and r["raw"]["location"] == SOURCE_TEXT
    assert (r["lat"], r["lon"]) == (35.781234, -78.641234)
    assert not hasattr(S, "WITHHELD") and not hasattr(S, "WITHHELD_NOTE")
    assert all("outFields=*" in x["source_url"] for x in TN.records()[0].values())


def test_nc_backfill_saves_the_owner_as_dwr_gives_it(tmp_path, monkeypatch):
    import test_nc_sso_history_ends as TH
    from ingest import nc_dwr_sso as N
    h, a = TH.pair()
    hist = {**h["raw"], "facility_owner": "Jane Doe"}
    saved = []
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(N, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(N, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(N, "permit_index", lambda: {})
    monkeypatch.setattr(N, "query_layer", lambda *x, **k: ([dict(hist)], {"layer": N.HIST_LAYER,
                                                                           "pages": [{"features": [{"attributes": dict(hist)}]}]}))
    monkeypatch.setattr(N, "save_raw", lambda sid, text, kind: saved.append((sid, text)) or (tmp_path / "raw.json"))
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"layer": N.SURVEY_LAYER, "features": [{"attributes": a}]}))
    N.main(["--file", str(source), "--backfill"])
    page = next(json.loads(t) for sid, t in saved if sid == N.HIST_ID)
    assert page["pages"][0]["features"][0]["attributes"]["facility_owner"] == "Jane Doe"
    history = json.loads((tmp_path / f"{N.HIST_ID}.json").read_text())["records"][0]
    assert history["raw"]["facility_owner"] == "Jane Doe"


# ---------------------------------------------------------------- Michigan: archived years without the narrative

def test_michigan_a_year_archived_without_the_narrative_fields_is_read_again(tmp_path, monkeypatch):
    from ingest import mi_egle_mienviro as M
    monkeypatch.setattr(M, "ARCHIVE_DIR", tmp_path)
    old_fields = [f for f in M.FIELDS if f not in M.NARRATIVE_FIELDS]
    common.write_json(M.archive_path("2010"), {"fields": old_fields, "rows": [{"submissionId": "1"}]})
    common.write_json(M.archive_path("2011"), {"fields": M.FIELDS, "rows": [{"submissionId": "2"}]})
    assert M.archive_lacks_narrative("2010") and not M.archive_lacks_narrative("2011")
    assert not M.archive_lacks_narrative("2012")                    # none archived: asked for as before
    assert M.read_archive("2010") == [{"submissionId": "1"}]        # still used until it is read again
    assert not hasattr(M, "WITHHELD_NOTE")


# ---------------------------------------------------------------- Montana: every field, DEQ's point

def test_montana_asks_for_every_field_and_keeps_the_row_and_the_point():
    import test_ingest_mt as TT
    from ingest import mt_deq_hab_map as M
    assert "outFields=*" in M.query_url()
    f = TT.row("P-1", "Example pond", "7/9/2026", None, public="No", x=-111.912345, y=46.712345)
    f["attributes"].update(desc_bloom="seen by Jane Doe, 555-123-4567", reporter_email="jdoe@example.com")
    saved = M.safe_rows({"features": [f]})["features"][0]
    assert saved["attributes"]["desc_bloom"] == "seen by Jane Doe, 555-123-4567"
    assert saved["geometry"] == {"x": -111.912345, "y": 46.712345}
    rec = M.build({"features": [f]}, TT.T0)[0][0]
    assert (rec["lat"], rec["lon"]) == (46.712345, -111.912345)
    assert rec["raw"]["row"]["reporter_email"] == "jdoe@example.com"
    kept = M.sanitized(rec)
    assert kept["raw"]["row"]["desc_bloom"] == "seen by Jane Doe, 555-123-4567" and kept["lat"] == 46.712345


# ---------------------------------------------------------------- Oregon OERS: the frozen archive read once more

def test_oregon_oers_ids_are_the_parents():
    import test_ingest_or as TO
    assert digest(TO.oers()[0].values()) == (10, "9c3b1b6d585f6f81")   # 5ca3d99c and the reader before 56d54dd5 alike


def oers_env(tmp_path, monkeypatch):
    """An events file as the reader before decision 57 left it (rows cut, points at three decimals, no read_version),
    DEQ's layer unchanged since (FROZEN_EDIT_MS), and the layer's rows as the fixture holds them."""
    import common
    import test_ingest_or as TO
    from ingest import or_deq_oers_spills as O
    monkeypatch.setattr(O, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)
    rows, _ = O.load_file(str(TO.FIX / "or_oers" / "rows.json"))
    recs, stats = O.build(rows, TO.FETCHED)
    for r in recs:
        r["raw"] = {k: v for k, v in r["raw"].items() if k not in ("Situation", "Name", "Address", *rows[0])}
        r["raw"]["_withheld"] = ["Situation", "Name", "Address"]
        if r["lat"] is not None:
            r["lat"], r["lon"] = round(r["lat"], 3), round(r["lon"], 3)
    meta = {**stats, "frozen": True, "layer_last_edit_ms": O.FROZEN_EDIT_MS}
    (tmp_path / f"{O.SOURCE_ID}.json").write_text(json.dumps({"source_id": O.SOURCE_ID, "ok": True, "meta": meta,
                                                                  "count": len(recs), "records": recs}))
    calls, saved = [], []
    monkeypatch.setattr(O, "metadata", lambda sess: {"name": "x", "hasStaticData": True,
                                                       "lastEditDate": O.FROZEN_EDIT_MS})
    # the layer answers every field for every row (the fixture's cut rows lack them but one)
    full = [{"Situation": "Caller reported sewage in the street", "Name": "Sewage - Example", "Address": "100 Example St",
             **r} for r in rows]
    monkeypatch.setattr(O, "query", lambda sess: calls.append(1) or [dict(r) for r in full])
    monkeypatch.setattr(O, "save_raw", lambda sid, body, ext: saved.append(json.loads(body)))
    return O, recs, calls, saved, tmp_path / f"{O.SOURCE_ID}.json"


def test_oregon_oers_archive_built_before_decision_57_is_read_once_and_frozen_again(tmp_path, monkeypatch):
    O, old, calls, saved, path = oers_env(tmp_path, monkeypatch)
    assert O.main([]) == 0 and calls == [1]
    d = json.loads(path.read_text())
    assert d["ok"] and d["meta"]["read_version"] == O.READ_VERSION and d["meta"]["frozen"] is True
    assert sorted(r["event_id"] for r in d["records"]) == sorted(r["event_id"] for r in old)
    by = {r["source_record_id"]: r for r in d["records"]}
    assert all({"Situation", "Name", "Address", "Lat_DD", "Lon_DD"} <= set(r["raw"]) for r in by.values())
    assert "_withheld" not in json.dumps(d["records"])
    assert (by["2099-0002"]["lat"], by["2099-0002"]["lon"]) == (44.123456, -123.654321)      # DEQ's point
    # the raw save says what it keeps: every field the layer answered
    assert saved[0]["out_fields"] == "*" and {"Situation", "Name", "Address"} <= set(saved[0]["fields"])
    assert saved[0]["fields"] == sorted({k for r in saved[0]["rows"] for k in r})
    assert not hasattr(O, "SAFE_FIELDS") and not hasattr(O, "NEVER_READ") and not hasattr(O, "POINT_DECIMALS")
    # frozen again: the next run reads the layer's metadata only
    assert O.main([]) == 0 and calls == [1]


def test_oregon_oers_a_failed_re_read_keeps_the_archive_and_tries_again(tmp_path, monkeypatch):
    O, old, calls, saved, path = oers_env(tmp_path, monkeypatch)
    good = O.query
    monkeypatch.setattr(O, "query", lambda sess: (_ for _ in ()).throw(RuntimeError("timeout")))
    assert O.main([]) == 1
    d = json.loads(path.read_text())
    assert d["ok"] is False and d["count"] == len(old) and "read_version" not in d["meta"]
    monkeypatch.setattr(O, "query", good)
    assert O.main([]) == 0 and calls == [1]
    assert json.loads(path.read_text())["meta"]["read_version"] == O.READ_VERSION


def test_oregon_oers_name_is_deqs_incident_title_and_stays_shown():
    import test_ingest_or as TO
    import yaml
    doc = yaml.safe_load((common.ROOT / "data/sources/or-deq-oers-spills-2013-2025.yaml").read_text())
    assert doc["raw_fields"] == {"reporter_contact": [], "customer_identifier": [], "description": ["Situation"]}
    r = TO.oers()[0]["2099-0001"]
    assert {"Name", "Situation", "Address"} <= set(r["raw"])
