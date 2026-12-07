"""Decision 57 (owner, 2026-11-25): saved data written before then still carried removal markers into the export.

Each reader below kept a cache, a saved state or earlier records that a build before 2026-11-25 wrote with "[house
number removed]", "[name removed]", "[phone removed]" or "[removed]" in place of the source's text, and nothing made it
read the source again. Each test shows that such a saved copy is read once more and the marker gives way to the source's
own text, that a copy saved by the current reader is not read again, and that record ids (public /event/<id>/
addresses) are unchanged.
"""
import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

import common

FIX = Path(__file__).parent / "fixtures"
AT = "2026-12-07T15:00:00Z"
HN = common.HOUSE_NUMBER_REMOVED


# ---------------------------------------------------------------- the common rule

def test_saved_with_markers_fits_only_the_same_text_with_its_markers_filled():
    assert common.saved_with_markers(f"{HN} BANKSIDE DR", "5502 BANKSIDE DR")
    assert common.saved_with_markers("Mr. & [name removed] (Private Property)", "Mr. & Mrs. Example (Private Property)")
    assert common.saved_with_markers("Cont'd On Site - Not [house number removed] Ft", "Cont'd On Site - Not 5 Ft")
    assert common.saved_with_markers("call [phone removed]  now", "call 555-0142 now")     # spacing aside
    assert not common.saved_with_markers(f"{HN} BANKSIDE DR", "5502 BANKSIDE LN")         # another street
    assert not common.saved_with_markers(f"{HN} BANKSIDE DR", "5502 Bankside Dr")         # a change of case
    assert not common.saved_with_markers("BANKSIDE DR", "5502 BANKSIDE DR")               # no marker: a revision
    assert not common.saved_with_markers(f"{HN} MAIN ST", f"{HN} MAIN ST")
    assert not common.saved_with_markers(None, "x") and not common.saved_with_markers(f"{HN} X", None)


# ---------------------------------------------------------------- Houston's history layer (HISTORY_VERSION)

class Response:
    def __init__(self, d):
        self.d = d

    def json(self):
        return self.d

    def raise_for_status(self):
        pass


def houston_layer(features, extra_fields=()):
    """A fake RSSO_Package layer: its description, its count and its pages (two rows a page)."""
    from ingest import tx_houston_sso_monthly as H
    calls = []

    def get(url):
        q = parse_qs(urlsplit(url).query)
        calls.append(q)
        if "/query?" not in url:
            return Response({"fields": [{"name": k} for k in (*H.HISTORY_FIELDS, *extra_fields)],
                             "maxRecordCount": 2, "advancedQueryCapabilities": {"supportsPagination": True},
                             "editingInfo": {"lastEditDate": 123}})
        if q.get("returnCountOnly") == ["true"]:
            return Response({"count": len(features)})
        i = int(q["resultOffset"][0])
        return Response({"features": copy.deepcopy(features[i:i + 2]), "exceededTransferLimit": i + 2 < len(features)})
    return get, calls


def houston_rows():
    """Two rows of the layer as it answers today: every field, the house number and the point as the City gives them."""
    rows = json.loads((FIX / "tx_houston_history.json").read_text())[:2]
    for i, f in enumerate(rows):
        f["attributes"].update(OBJECTID=i + 1, ADDRESS=f"{5502 + i} BANKSIDE DR", FLOWLOCATION="Cont'd On Site - Not 5 ft",
                               LATITUDE=13804655.93, LONGITUDE=3085471.57, LOCATION="Backyard",
                               ACTION="Cleared main line", CITY="HOUSTON", ZIP=77096)
        f["geometry"] = {"x": [-95.4824264994976, -95.6371234567891][i], "y": 29.660940000217405}
    return rows


def houston_cache_before_decision_57(rows):
    """The cache a build before 2026-11-25 saved: the selected fields only, the house number and the five feet cut,
    the point at three decimals, under HISTORY_VERSION 2."""
    from ingest import tx_houston_sso_monthly as H
    feats = []
    for f in rows:
        a = {k: v for k, v in f["attributes"].items() if k in H.HISTORY_FIELDS}
        a["ADDRESS"] = a["ADDRESS"].replace(a["ADDRESS"].split()[0], HN)
        a["FLOWLOCATION"] = f"Cont'd On Site - Not {HN} ft"
        g = {"x": round(f["geometry"]["x"], 3), "y": round(f["geometry"]["y"], 3)}
        feats.append({"attributes": a, "geometry": g, "fetched_at": "2026-11-22T20:00:00Z",
                      "layer_updated_at": "2026-11-22T00:00:00Z"})
    return {"features": feats, "current_count": len(rows), "last_edit": 123, "read_at": "2026-11-22T20:00:00Z",
            "checked_at": "2026-11-22T20:00:00Z", "parser_version": 2}


def test_houston_history_address_keeps_its_house_number_and_every_field():
    from ingest import tx_houston_sso_monthly as H
    f = H.safe_history_feature(houston_rows()[0])
    assert f["attributes"]["ADDRESS"] == "5502 BANKSIDE DR"
    assert f["attributes"]["ACTION"] == "Cleared main line" and f["attributes"]["LOCATION"] == "Backyard"
    r = H.history_record(f, {"read_at": AT, "last_edit": 123})
    assert r["outfall_name"] == r["raw"]["location"] == "5502 BANKSIDE DR"
    assert r["raw"]["_no_water_reason"].endswith("Cont'd On Site - Not 5 ft")
    # the projected LATITUDE/LONGITUDE are kept with the row and never read as degrees
    assert (r["lat"], r["lon"]) == (29.660940000217405, -95.4824264994976)
    assert r["raw"]["history"]["attributes"]["LATITUDE"] == 13804655.93
    assert "not degrees" in r["raw"]["history"]["coordinate_note"]
    assert "removed" not in json.dumps(r)


def test_houston_a_version_2_cache_is_read_again_once_and_its_markers_are_gone():
    from ingest import tx_houston_sso_monthly as H
    rows = houston_rows()
    held = houston_cache_before_decision_57(rows)
    before = {r["event_id"] for r in H.enrich_history([], held, {})}
    assert all(HN in r["outfall_name"] for r in H.enrich_history([], held, {}))
    get, calls = houston_layer(rows, extra_fields=("LATITUDE", "LONGITUDE", "LOCATION", "ACTION", "CITY", "ZIP"))
    fresh = H.read_history(held, AT, get)
    assert [q["resultOffset"][0] for q in calls if "resultOffset" in q] == ["0"]      # read in full once
    assert all(q["outFields"] == ["*"] for q in calls if "outFields" in q)
    assert fresh["parser_version"] == H.HISTORY_VERSION == 3
    recs = {r["event_id"]: r for r in H.enrich_history([], fresh, {})}
    assert set(recs) == before == {"tx-houston-sso-monthly:1075", "tx-houston-sso-monthly:57707"}
    assert recs["tx-houston-sso-monthly:1075"]["outfall_name"] == "5502 BANKSIDE DR"
    assert recs["tx-houston-sso-monthly:57707"]["lon"] == -95.6371234567891          # the layer's point, not cut
    assert "removed" not in json.dumps(list(recs.values()))
    # the cache now saved is the current version's: the next run asks only the description and the count
    calls.clear()
    again = H.read_history(fresh, "2026-12-07T16:00:00Z", get)
    assert len(calls) == 2 and not any("resultOffset" in q for q in calls)
    assert again["features"] == fresh["features"]


def test_houston_a_version_3_cache_with_the_same_edit_time_and_count_is_not_read_again():
    from ingest import tx_houston_sso_monthly as H
    rows = houston_rows()
    held = {"features": [H.safe_history_feature(f) for f in rows], "current_count": 2, "last_edit": 123,
            "read_at": AT, "checked_at": AT, "parser_version": H.HISTORY_VERSION}
    get, calls = houston_layer(rows)
    out = H.read_history(held, "2026-12-07T16:00:00Z", get)
    assert len(calls) == 2 and out["features"] == held["features"] and out["checked_at"] == "2026-12-07T16:00:00Z"


def test_houston_run_reads_a_saved_version_2_history_again_and_keeps_record_ids(tmp_path):
    from ingest import tx_houston_sso_monthly as H
    from tests.test_ingest_tx_houston_sso import _fake_pages
    from tests.test_tx_houston_history import combined_get
    rows = houston_rows()
    state, out = tmp_path / "state.json", tmp_path / "events.json"
    get, _ = combined_get()
    assert H.run(AT, state, out, get=get, tceq_path=None, pages_of=_fake_pages) == 0
    ids_before = sorted(r["event_id"] for r in json.loads(out.read_text())["records"])
    st = json.loads(state.read_text())
    st["history"] = houston_cache_before_decision_57(rows)
    state.write_text(json.dumps(st))
    layer, _ = houston_layer(rows)

    def both(url, headers=None):
        return layer(url) if "RSSO_Package" in url else get(url, headers) if headers else get(url)
    assert H.run("2026-12-07T16:00:00Z", state, out, get=both, tceq_path=None, pages_of=_fake_pages) == 0
    doc = json.loads(out.read_text())
    recs = {r["source_record_id"]: r for r in doc["records"]}
    assert recs["1075"]["outfall_name"] == "5502 BANKSIDE DR"
    assert "removed" not in json.dumps(doc["records"])
    assert json.loads(state.read_text())["history"]["parser_version"] == H.HISTORY_VERSION
    # every id the earlier run wrote is still written (the layer here lists only two rows: the others are kept)
    assert set(ids_before) <= {r["event_id"] for r in doc["records"]}
    q = parse_qs(urlsplit(doc["meta"]["history"]["query_template"].format(source_record_id="1075")).query)
    assert q["outFields"] == ["*"]


# ---------------------------------------------------------------- Michigan MiEnviro (--backfill re-reads the archive)

def test_michigan_backfill_reads_a_year_archived_before_decision_57_again_ids_kept_no_false_revision(tmp_path,
                                                                                                        monkeypatch):
    """The live records carry the marker in featureNumber, featureDescription and responsiblePartyName, saved with the
    archive year: the next --backfill (refresh input "mi_egle_mienviro") reads that year again (its saved field list
    lacks the narrative fields) and EGLE's text replaces the marker, with no revision and no marker kept as an old
    value. A year archived by the current reader is not asked again."""
    from ingest import mi_egle_mienviro as M
    from tests import test_ingest_mi_backfill as MB
    env = MB.env.__wrapped__(tmp_path, monkeypatch)
    hist = {y: MB.year_rows(y, 2) for y in range(2001, 2027)}
    for r in hist[2005]:
        r.update(featureNumber="Curb in front of 448 Munson", featureDescription="Manhole SSM-599",
                 responsiblePartyName="Example Communities, Incorporated, c/o Pat Example COO")
    first = MB.run(env, monkeypatch, MB.Service(hist), "--backfill")
    ids_2005 = {r["event_id"] for r in first["records"] if (r.get("started_at") or "").startswith("2005")}
    assert len(ids_2005) == 2
    # the year and the records as a build before 2026-11-25 saved them
    marked = {"featureNumber": f"Curb in front of {HN} Munson", "featureDescription": "Manhole SSM-599",
              "responsiblePartyName": "Example Communities, Incorporated, c/o [name removed] COO"}
    arc = env / "archive" / "2005.json"
    a = json.loads(arc.read_text())
    a["fields"] = [f for f in a["fields"] if f not in M.NARRATIVE_FIELDS]
    a["rows"] = [{**r, **marked} for r in a["rows"]]
    arc.write_text(json.dumps(a))
    ev = env / "events" / f"{M.SOURCE_ID}.json"
    doc = json.loads(ev.read_text())
    for r in doc["records"]:
        if r["event_id"] in ids_2005:
            r["raw"].update(marked)
            # an earlier version kept as saved (TRACKED fields only), its feature saved with the marker
            r["raw"]["_revisions"] = [{"seen_until": "2026-11-04T00:00:00Z", "reportStatusId": "IN_PROCESS",
                                       "featureNumber": marked["featureNumber"]}]
            r["outfall_name"] = f"Curb in front of {HN} Munson - Manhole SSM-599"
            r["discharger_name"] = marked["responsiblePartyName"]
    ev.write_text(json.dumps(doc))
    svc = MB.Service(hist)
    again = MB.run(env, monkeypatch, svc, "--backfill")
    assert "2005" in svc.asked and "2004" not in svc.asked                 # only the year archived without them
    recs = {r["event_id"]: r for r in again["records"] if r["event_id"] in ids_2005}
    assert set(recs) == ids_2005
    for r in recs.values():
        assert r["outfall_name"] == "Curb in front of 448 Munson - Manhole SSM-599"
        assert r["discharger_name"] == "Example Communities, Incorporated, c/o Pat Example COO"
        assert r["raw"]["_revisions"] == [{"seen_until": "2026-11-04T00:00:00Z", "reportStatusId": "IN_PROCESS",
                                           "featureNumber": "Curb in front of 448 Munson"}]   # no false revision
        assert "removed" not in json.dumps(r)
    assert "removed" not in arc.read_text()


def test_michigan_a_real_change_beside_a_marker_keeps_egles_text_as_the_old_value():
    from ingest import mi_egle_mienviro as M
    from tests import test_ingest_mi_backfill as MB
    row = {**MB.year_rows(2005, 1)[0], "featureNumber": "Curb in front of 448 Munson",
           "featureDescription": "Manhole SSM-599", "reportStatusId": "COMPLETE"}
    prev = {"event_id": f"{M.SOURCE_ID}:{M.row_key(row)}", "fetched_at": "2026-11-04T00:00:00Z",
            "raw": {**row, "featureNumber": f"Curb in front of {HN} Munson", "reportStatusId": "IN_PROCESS"}}
    r = M.build_record(row, AT, prev, {})
    assert r["event_id"] == prev["event_id"]
    rev = r["raw"]["_revisions"][-1]
    assert rev["reportStatusId"] == "IN_PROCESS" and rev["featureNumber"] == "Curb in front of 448 Munson"
    assert "removed" not in json.dumps(r)


# ---------------------------------------------------------------- Maryland MDE 2005-2023 (frozen table, parser_version)

def test_maryland_history_a_file_of_an_older_parser_version_reads_the_frozen_table_once(tmp_path, monkeypatch):
    from ingest.generic import runner, socrata
    from tests import test_md_mde_history as MH
    rows_csv, meta = MH.saved(tmp_path)
    out = tmp_path / "md-hist.json"
    monkeypatch.setattr(runner, "EVENTS_DIR", tmp_path / "events")
    MH.newer_events(tmp_path)
    src = MH.small_block_dir(tmp_path)
    assert runner.run(MH.SID, file=str(rows_csv), meta_file=str(meta), out=str(out), sources_dir=src) == 0
    doc = json.loads(out.read_text())
    ids = sorted(r["event_id"] for r in doc["records"])
    assert doc["meta"]["parser_version"] == 2
    # the file as a build before 2026-11-25 wrote it: no parser_version, MDE's names replaced by the marker
    _, block = runner.load_source(MH.SID, src)
    monkeypatch.setattr(socrata, "current_version", lambda b, s: "1677163934")
    assert runner.keep_unchanged(MH.SID, block, out, "2026-12-07T15:00:00Z")      # the current file is kept
    doc = json.loads(out.read_text())
    doc["meta"].pop("parser_version")
    cum = next(r for r in doc["records"] if r["raw"]["row"]["municipality_facility"] == "Cumberland, City of")
    cum["raw"]["row"]["location"] = cum["outfall_name"] = "Outfall 004 [name removed] Creek"
    cum["raw"]["row"]["municipality_facility"] = cum["discharger_name"] = "[name removed], City of"
    out.write_text(json.dumps(doc))
    assert runner.keep_unchanged(MH.SID, block, out, "2026-12-07T16:00:00Z") is None   # the table must be read
    assert runner.run(MH.SID, file=str(rows_csv), meta_file=str(meta), out=str(out), sources_dir=src) == 0
    doc = json.loads(out.read_text())
    assert sorted(r["event_id"] for r in doc["records"]) == ids
    cum = next(r for r in doc["records"] if r["event_id"] == cum["event_id"])
    assert cum["outfall_name"] == "Outfall 004 Wills Creek" and cum["discharger_name"] == "Cumberland, City of"
    assert not cum["raw"].get("_revisions")                    # the source's text filling a marker is no revision
    assert "removed" not in json.dumps(doc["records"])
    assert doc["meta"]["parser_version"] == 2
    assert runner.keep_unchanged(MH.SID, block, out, "2026-12-07T17:00:00Z")      # then only the version again


def test_generic_revisions_and_tracked_values_take_the_source_text_over_a_saved_marker():
    from ingest.generic import runner
    block = {"history": {"revisions": True, "track": ["place"]}}
    prev = [{"event_id": "x:1", "fetched_at": "2026-11-20T00:00:00Z",
             "raw": {"row": {"place": f"{HN} Main St", "cause": "Grease"},
                     "_seen": {"place": [{"value": f"{HN} Main St", "first_seen_at": "2026-11-20T00:00:00Z"}]},
                     "_revisions": [{"replaced_at": "2026-11-21T00:00:00Z",
                                     "old_values": {"place": f"{HN} Main St"}}]}}]
    rec = {"event_id": "x:1", "fetched_at": AT, "raw": {"row": {"place": "12 Main St", "cause": "Roots"}}}
    runner.carry_history([rec], prev, block, AT)
    assert rec["raw"]["_revisions"][-1]["old_values"] == {"cause": "Grease"}     # a real change, and only it
    assert rec["raw"]["_revisions"][0]["old_values"] == {"place": "12 Main St"}
    assert rec["raw"]["_seen"]["place"] == [{"value": "12 Main St", "first_seen_at": "2026-11-20T00:00:00Z"}]
    assert "removed" not in json.dumps(rec)


# ---------------------------------------------------------------- Ohio NEORSD (frozen attributes of earlier overflows)

def test_ohio_an_earlier_overflows_location_saved_with_a_marker_takes_the_layers_text(tmp_path):
    from ingest import oh_neorsd_cso as NE
    from tests import test_ingest_oh as OH
    loc = "W. 114th St. & Peony Ave., Behind 11406 W. 114th.St."
    docs = OH._neorsd_docs()
    OH._cso057(docs)["LOCATION"] = loc
    st = tmp_path / "s.json"
    first, _ = NE.run(docs, OH.NOW, st)
    old_id = next(r["event_id"] for r in first if r["outfall_id"] == "057")
    state = json.loads(st.read_text())
    for ev in state["events"].values():
        if ev["cso"] == "057":
            ev["attributes"]["LOCATION"] = f"W. 114th St. & Peony Ave., Behind {HN} W. 114th.St."
    state["events"]["002:wet:2026-10-17T12:00:00Z"] = {**next(iter(
        e for e in state["events"].values() if e["cso"] == "002")), "start": "2026-10-17T12:00:00Z"}
    state["events"]["002:wet:2026-10-17T12:00:00Z"]["attributes"] = {
        **state["events"]["002:wet:2026-10-17T12:00:00Z"]["attributes"], "LOCATION": f"Overflow @ {HN} Old Name"}
    st.write_text(json.dumps(state))
    a = OH._cso057(docs)                                   # a newer overflow: the earlier one is no longer updated
    a.update(WWOVERFLOWSTART=1794200000000, LASTOVERFLOWSTART=1794200000000, WWOVERFLOWEND=1794203600000,
             LASTOVERFLOWEND=1794203600000)
    recs, meta = NE.run(docs, OH.LATER, st)
    by = {r["event_id"]: r for r in recs}
    assert by[old_id]["outfall_name"] == "CSO-057 " + loc
    assert by[old_id]["raw"]["layer"]["LOCATION"] == loc and meta["poll"]["text_restored"] >= 1
    # text that the layer's does not fill (another wording) stays as saved
    assert by["oh-neorsd-cso-notification-map:002:wet:2026-10-17T12:00:00Z"]["raw"]["layer"]["LOCATION"] == \
        f"Overflow @ {HN} Old Name"
    assert {r["event_id"] for r in first} <= set(by)


# ---------------------------------------------------------------- Georgia EPD (settled records, REBUILD_VERSION)

def test_georgia_an_events_file_of_an_older_rebuild_version_is_rebuilt_once_from_the_archive(tmp_path, monkeypatch):
    from ingest import ga_epd_spills as G
    from tests import test_ingest_ga as GT
    ev = tmp_path / "events"
    ev.mkdir()
    for mod in (common, G):
        monkeypatch.setattr(mod, "EVENTS_DIR", ev)
    monkeypatch.setattr(G, "EPA_EVENTS", ev / "echo-sewer-overflow.json")
    monkeypatch.setattr(G, "EPA_DROPPED", tmp_path / "dropped.json")
    monkeypatch.setattr(G, "ARCHIVE", tmp_path / "archive")
    old_row = GT.row(SPILL_BEGIN_DATE="2026-10-20", OVERFLOW_LOCATION="1398 Blvd Lorraine SW Atlanta, Georgia 30311")
    p1, p2 = GT.posting("2026-11-02", [old_row, GT.row()]), GT.posting("2026-11-03", [GT.row()])
    for ymd, _, content, lm in (p1, p2):
        G.keep_posting(ymd, content, lm, "2026-11-04T00:00:00Z")
    recs, _ = GT.run([p1, p2])
    aged = next(r for r in recs if r["raw"].get("_aged_out_after"))
    aged["outfall_name"] = aged["raw"]["row"]["overflow_location"] = "1398 Blvd [name removed] Atlanta, Georgia 30311"
    ids = sorted(r["event_id"] for r in recs)
    (ev / "ga-epd-spills.json").write_text(json.dumps({"source_id": G.SOURCE_ID, "ok": True, "records": recs,
                                                       "meta": {"last_posting_read": "2026-11-03"}}))
    monkeypatch.setattr(G, "fetch_postings", lambda *a, **k: ([p2], "20261103"))
    assert G.main(["--no-layer"]) == 0
    doc = json.loads((ev / "ga-epd-spills.json").read_text())
    assert sorted(r["event_id"] for r in doc["records"]) == ids
    again = next(r for r in doc["records"] if r["event_id"] == aged["event_id"])
    assert again["raw"]["row"]["overflow_location"] == "1398 Blvd Lorraine SW Atlanta, Georgia 30311"
    assert again["raw"]["_aged_out_after"] and "removed" not in json.dumps(doc["records"])
    assert doc["meta"]["rebuild_version"] == G.REBUILD_VERSION and doc["meta"]["rebuilt"]["postings_applied"] == 2
    # the next hourly run applies the day's posting only
    monkeypatch.setattr(G, "saved_postings", lambda *a: pytest.fail("rebuilt again"))
    assert G.main(["--no-layer"]) == 0
    doc = json.loads((ev / "ga-epd-spills.json").read_text())
    assert doc["meta"]["rebuild_version"] == G.REBUILD_VERSION and "rebuilt" not in doc["meta"]


# ---------------------------------------------------------------- Delaware DERNS (saved details, DETAIL_FORMAT)

def test_delaware_a_detail_saved_before_decision_57_is_read_once_more_without_a_revision():
    from ingest import de_dnrec_derns as D
    from tests import test_ingest_de as DT
    from datetime import datetime, timezone
    st = DT.state_with_details()
    old = st["rows"]["2026-2850"]
    old["detail"] = {**old["detail"], "location": f"Manhole in front of {HN} Example Road, Newark, DE 19711"}
    for k in D.DETAIL_RAW:
        old["detail"].pop(k, None)
    old.pop("detail_format")
    for k in ("2026-2849", "2026-2844"):
        st["rows"][k]["detail_format"] = 1
    now = datetime(2027, 1, 20, tzinfo=timezone.utc)                       # past RECHECK_DAYS for every release
    never = [k for k, e in st["rows"].items() if e.get("detail") is None]  # never read: due first, as before
    due = D.due_for_detail(st, now, len(never) + 1)
    assert due == [*never, "2026-2850"]                                     # then the marked one, within the limit
    st["rows"]["2026-2849"]["detail_format"] = D.DETAIL_FORMAT
    assert D.due_for_detail(st, now, 40) == [*never, "2026-2850", "2026-2844"]   # a current-format detail is not due

    class Fake:
        def detail(self, key):
            return D.parse_detail((DT.FIX / "derns_detail_water.html").read_text())
    n = D.read_details(Fake(), st, ["2026-2850"], "2027-01-20T00:00:00Z")
    assert n["details_read_again"] == 1 and n["details_changed"] == 0 and "revisions" not in old
    assert old["detail_format"] == D.DETAIL_FORMAT and old["detail_hash"] != "h0"
    recs, _ = DT.records(st)
    r = recs["2026-2850"]
    assert r["event_id"] == f"{D.SOURCE_ID}:2026-2850"
    assert r["raw"]["location_text"] == "Manhole in front of 1234 Example Road, Newark, DE 19711"
    assert r["raw"]["facility_address"] == "9876 Example Street" and r["raw"]["contact_name"] == "Pat Example"
    assert "removed" not in json.dumps(r)
    assert "2026-2850" not in D.due_for_detail(st, now, 40)


# ---------------------------------------------------------------- New York SPRTK (chains outside the window)

def sprtk_tab(description):
    row = {"Notification ID": "2247918773913751", "SPRTK Air Date Time": "11/07/2025 18:30:16",
           "Notification Status": "New", "POTW/POSS Name": "Village of Example POSS", "POTW/POSS ID": "NYS300045",
           "Street Number": "24", "Street Name": "Example Dr", "City": "Example", "County Name": "Rockland",
           "Discharge Start Date": "11/07/2025 18:00:00", "Discharge End Date": "11/07/2025 20:00:00",
           "Duration": "2 Hours", "Quantity": "100 Gallons Estimated", "Treated State": "Untreated",
           "Discharge Description": description, "Reason": "Blockage", "Receiving Water Body": "Example Brook"}
    return [{"tab": "November 2025", "rows": [row]}]


def sprtk_main(monkeypatch, tabs, previous):
    from ingest import ny_sprtk as S
    monkeypatch.setattr(S, "fetch_workbook", lambda *a: (b"", {"via": "file", "fetched_at": AT}))
    monkeypatch.setattr(S, "read_workbook", lambda *a: tabs)
    monkeypatch.setattr(S, "load_dischargers", lambda: ({}, set()))
    monkeypatch.setattr(S, "load_echo", lambda: {})
    monkeypatch.setattr(S, "place", lambda *a: {"slugs": [], "match": "none", "note": {}})
    monkeypatch.setattr(S, "read_json", lambda *a, **k: {"records": copy.deepcopy(previous)})
    captured = []
    monkeypatch.setattr(S, "write_events", lambda sid, records, **kw: captured.extend(records))
    assert S.main(["--since", "30"]) == 0
    return {r["event_id"]: r for r in captured}


def test_new_york_a_saved_chain_with_a_marker_is_written_again_outside_the_window(monkeypatch):
    text = "Called by the homeowner of 24 Example Dr"
    written = sprtk_main(monkeypatch, sprtk_tab(text), [])     # outside the 30-day window: nothing written
    assert written == {}
    from ingest import ny_sprtk as S
    monkeypatch.setattr(S, "read_json", lambda *a, **k: {})
    captured = []
    monkeypatch.setattr(S, "write_events", lambda sid, records, **kw: captured.extend(records))
    monkeypatch.setattr(S, "fetch_workbook", lambda *a: (b"", {"via": "file", "fetched_at": AT}))
    monkeypatch.setattr(S, "read_workbook", lambda *a: sprtk_tab(text))
    assert S.main(["--backfill"]) == 0
    saved = copy.deepcopy(captured)
    eid = f"{S.SOURCE_ID}:2247918773913751"
    assert [r["event_id"] for r in saved] == [eid]
    marked = copy.deepcopy(saved)
    marked[0]["raw"]["row"]["Discharge Description"] = f"Called by the homeowner of {HN} Example Dr"
    out = sprtk_main(monkeypatch, sprtk_tab(text), marked)
    assert list(out) == [eid] and out[eid]["raw"]["row"]["Discharge Description"] == text
    assert "removed" not in json.dumps(out[eid])
    # a saved chain with no marker outside the window is kept as saved, not written again
    unmarked = copy.deepcopy(saved)
    unmarked[0]["raw"]["_kept_as_saved"] = True
    out = sprtk_main(monkeypatch, sprtk_tab(text), unmarked)
    assert out[eid]["raw"].get("_kept_as_saved") is True


# ---------------------------------------------------------------- KUB and Florida PNP (read again by --backfill)

def test_kub_a_month_read_again_replaces_the_saved_row_and_keeps_its_id():
    """KUB's marked records are months older than the hourly read: the next --backfill (refresh input
    "tn_kub_sso_log") reads them again; take() replaces the saved row, the id is the key-only street's."""
    from datetime import date
    from ingest import tn_kub_sso_log as K
    item = {"date": "2026-03-10T04:00:00.000+00:00", "time": "1970-01-01T21:05:00.000+00:00",
            "location": "7824 Ellisville Ln", "volume": "200", "status": "Complete", "completionDate": None}
    rows, _ = K.parse({"meta": {"start": 0, "total": 1}, "customerSsoLog": [item]})
    saved = {**rows[0], "location": f"{HN} Ellisville Ln"}
    rid = K.row_key(saved)
    state = {"rows": {rid: {"row": saved, "hash": K.row_hash(saved), "ident": K.ident(saved),
                            "first_seen_at": "2026-11-18T00:00:00Z", "last_seen_at": "2026-11-18T00:00:00Z"}}}
    n = K.take(state, date(2026, 3, 1), date(2026, 3, 31), rows, AT)
    assert n["revised"] == 1 and list(state["rows"]) == [rid]
    r = K.to_record(rid, state["rows"][rid])
    assert r["event_id"] == f"{K.SOURCE_ID}:{rid}" and r["outfall_name"] == "7824 Ellisville Ln"


def test_florida_a_notice_read_again_from_the_full_layer_takes_deps_text_and_keeps_its_id():
    """Florida's marked records are notices older than the 30-day layer: the next --backfill (refresh input
    "fl_dep_pnp", layer 1) reads them again; build() rebuilds each from DEP's attributes, the id from the
    notice's number and report time."""
    import test_fl_dep_pnp as FT
    from ingest import fl_dep_pnp as P
    a = FT._row(5, INCIDENT_NUMBER=202611401, OBJECTID=41, INCIDENT_NAME="Lift station 12 at 5502 Example Dr",
                FACILITY_NAME="City of Example (Example Waste Water Plant)",
                INCIDENT_REPORT="Wastewater Type: Untreated Cause: Pipe Failure Spill Volume: 300 gallons")
    fresh, _ = P.build([a], AT, [], permits={})
    saved = copy.deepcopy(fresh[0])
    saved["outfall_name"] = saved["raw"]["INCIDENT_NAME"] = f"Lift station 12 at {HN} Example Dr"
    saved["discharger_name"] = saved["raw"]["FACILITY_NAME"] = "City of Example([name removed] Waste Water Plant)"
    again, _ = P.build([a], AT, [saved], permits={}, full_layer=True)
    assert [r["event_id"] for r in again] == [saved["event_id"]]
    assert again[0]["outfall_name"] == "Lift station 12 at 5502 Example Dr"
    assert again[0]["discharger_name"] == "City of Example (Example Waste Water Plant)"
    assert "removed" not in json.dumps(again)


def test_delaware_a_stale_detail_that_cannot_be_read_again_keeps_the_saved_one_and_the_feed_healthy(monkeypatch,
                                                                                                    tmp_path):
    from ingest import de_dnrec_derns as D
    from tests import test_ingest_de as DT
    st = DT.state_with_details()
    for e in st["rows"].values():
        if e.get("detail") is None:                  # every candidate read before, by the current reader
            e.update(detail=D.safe_detail(D.parse_detail((DT.FIX / "derns_detail_ground.html").read_text())),
                     detail_hash="h0", detail_read_at=DT.T0, detail_format=D.DETAIL_FORMAT)
    marked = st["rows"]["2026-2850"]
    marked["detail"]["location"] = f"Manhole in front of {HN} Example Road, Newark, DE 19711"
    marked.pop("detail_format")
    st["backfilled_at"] = DT.T0
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(D, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(D, "save_raw", lambda *a, **k: None)
    (tmp_path / "state.json").write_text(json.dumps(st))
    asked = []

    class Refused(D.Client):
        def __init__(self):
            super().__init__(pause=0)

        def recent(self, pages):
            return DT.listing()

        def detail(self, key):
            asked.append(key)
            return None                              # a refusal page in place of the detail
    monkeypatch.setattr(D, "Client", Refused)
    clock = {"t": "2027-01-20T00:00:00Z"}
    monkeypatch.setattr(D, "now_iso", lambda: clock["t"])
    assert D.main([]) == 0
    out = json.loads((tmp_path / f"{D.SOURCE_ID}.json").read_text())
    assert asked == ["2026-2850"] and out["ok"] is True
    assert out["meta"]["counts"]["details_not_read_again"] == 1
    r = next(x for x in out["records"] if x["source_record_id"] == "2026-2850")
    assert HN in r["raw"]["location_text"]                         # the saved detail stays until it is read
    clock["t"] = "2027-01-20T01:00:00Z"                            # within RETRY_HOURS: not asked again
    assert D.main([]) == 0 and asked == ["2026-2850"]
    clock["t"] = "2027-01-21T02:00:00Z"
    assert D.main([]) == 0 and asked == ["2026-2850", "2026-2850"]


# ---------------------------------------------------------------- review of 2026-12-07: what a marker may stand for

def test_a_marker_is_filled_only_by_text_of_the_shape_its_scrub_cut():
    saved = f"Curb in front of {HN} Munson"
    # the hidden value cannot be compared: a fill of the right shape counts as the fill, the source's text is kept
    assert common.saved_with_markers(saved, "Curb in front of 448 Munson")
    assert common.saved_with_markers(saved, "Curb in front of 123 Munson")
    assert not common.saved_with_markers(saved, "Curb behind 448 Munson")              # a change outside the marker
    assert not common.saved_with_markers(saved, "Curb in front of Main St Munson")     # the wrong shape
    assert not common.saved_with_markers(HN, "Main St")
    assert common.saved_with_markers("Unit [house number removed]", "Unit 12-14")
    assert common.saved_with_markers("c/o [name removed] COO", "c/o Pat Example COO")
    assert not common.saved_with_markers("c/o [name removed] COO", "c/o 448 Example COO")
    assert common.saved_with_markers("call [phone removed]", "call (302) 555-0142")
    assert not common.saved_with_markers("call [phone removed]", "call Pat")
    assert common.saved_with_markers("write [email removed]", "write pat.example@example.org")
    assert not common.saved_with_markers("write [email removed]", "write Pat")
    assert common.saved_with_markers("Cause: [removed] Pipe Material: DIP", "Cause: Broken pipe Pipe Material: DIP")
    assert not common.saved_with_markers("[removed]", "x" * 121)


def test_generic_revisions_a_change_outside_the_marker_or_of_the_wrong_shape_is_a_revision():
    from ingest.generic import runner
    block = {"history": {"revisions": True}}
    for new, revised in (("Curb in front of 123 Munson", False), ("Curb behind 448 Munson", True),
                         ("Curb in front of Main St Munson", True)):
        prev = [{"event_id": "x:1", "fetched_at": "2026-11-20T00:00:00Z",
                 "raw": {"row": {"place": f"Curb in front of {HN} Munson"}}}]
        rec = {"event_id": "x:1", "fetched_at": AT, "raw": {"row": {"place": new}}}
        runner.carry_history([rec], prev, block, AT)
        assert bool(rec["raw"].get("_revisions")) is revised, new


def test_michigan_a_change_outside_the_marker_is_a_revision():
    from ingest import mi_egle_mienviro as M
    from tests import test_ingest_mi_backfill as MB
    row = {**MB.year_rows(2005, 1)[0], "featureNumber": "Curb behind 448 Munson"}
    prev = {"event_id": f"{M.SOURCE_ID}:{M.row_key(row)}", "fetched_at": "2026-11-04T00:00:00Z",
            "raw": {**row, "featureNumber": f"Curb in front of {HN} Munson"}}
    r = M.build_record(row, AT, prev, {})
    assert r["raw"]["_revisions"][-1]["featureNumber"] == f"Curb in front of {HN} Munson"


def test_ohio_text_is_restored_only_from_the_same_feature(tmp_path):
    from ingest import oh_neorsd_cso as NE
    from tests import test_ingest_oh as OH
    loc = "W. 114th St. & Peony Ave., Behind 11406 W. 114th.St."
    docs = OH._neorsd_docs()
    OH._cso057(docs)["LOCATION"] = loc
    st = tmp_path / "s.json"
    NE.run(docs, OH.NOW, st)
    state = json.loads(st.read_text())
    marked = f"W. 114th St. & Peony Ave., Behind {HN} W. 114th.St."
    base = next(e for e in state["events"].values() if e["cso"] == "057")
    others = {"057:wet:2026-10-01T12:00:00Z": {"OBJECTID": 999999},              # another feature, same outfall
              "057:wet:2026-10-02T12:00:00Z": {"_measurement": "another layer"}}  # the same OBJECTID, another layer
    for key, change in others.items():
        state["events"][key] = {**copy.deepcopy(base), "start": key.split(":", 2)[2],
                                "attributes": {**base["attributes"], "LOCATION": marked, **change}}
    state["events"]["057:wet:2026-10-03T12:00:00Z"] = {**copy.deepcopy(base), "start": "2026-10-03T12:00:00Z",
                                                       "attributes": {**base["attributes"], "LOCATION": marked}}
    st.write_text(json.dumps(state))
    recs, meta = NE.run(docs, OH.LATER, st)
    by = {r["source_record_id"]: r for r in recs}
    assert by["057:wet:2026-10-03T12:00:00Z"]["raw"]["layer"]["LOCATION"] == loc        # the same feature: filled
    for key in others:                                                                     # text fits, feature differs
        assert by[key]["raw"]["layer"]["LOCATION"] == marked
    assert meta["poll"]["text_restored"] == 1


def _derns_stale(detail_changes: dict):
    from ingest import de_dnrec_derns as D
    from tests import test_ingest_de as DT
    st = DT.state_with_details()
    old = st["rows"]["2026-2850"]
    old["detail"] = {**old["detail"], **detail_changes}
    for k in D.DETAIL_RAW:
        old["detail"].pop(k, None)
    old.pop("detail_format")

    class Fake:
        def detail(self, key):
            return D.parse_detail((DT.FIX / "derns_detail_water.html").read_text())
    return D, DT, st, old, Fake()


def test_delaware_a_field_dnrec_changed_before_the_re_read_is_a_revision_and_a_filled_marker_is_not():
    D, DT, st, old, client = _derns_stale({
        "quantity": "100 gallons",                                              # DNREC later wrote 12,000 gallons
        "location": f"Manhole in front of {HN} Example Road, Newark, DE 19711"})
    n = D.read_details(client, st, ["2026-2850"], "2027-01-20T00:00:00Z")
    assert n["details_read_again"] == 1 and n["details_changed"] == 1
    assert old["revisions"] == [{"seen_at": "2027-01-20T00:00:00Z", "previous_hash": "h0",
                                 "fields_changed": ["quantity"]}]
    r = DT.records(st)[0]["2026-2850"]
    assert r["volume_gal"] == 12000 and r["raw"]["_revisions"][0]["fields_changed"] == ["quantity"]
    assert "removed" not in json.dumps(r)
    # a location changed outside the marker is a change too
    D, DT, st, old, client = _derns_stale({"location": f"Pump station at {HN} Example Road, Newark, DE 19711"})
    D.read_details(client, st, ["2026-2850"], "2027-01-20T00:00:00Z")
    assert old["revisions"][0]["fields_changed"] == ["location"]


def test_delaware_a_recent_release_whose_re_read_failed_waits_for_its_back_off():
    from datetime import datetime, timezone
    D, DT, st, old, _ = _derns_stale({"location": f"Manhole in front of {HN} Example Road, Newark, DE 19711"})
    for k, e in st["rows"].items():
        if e.get("detail") is None or k != "2026-2850":
            e.update(detail=e.get("detail") or {}, detail_format=D.DETAIL_FORMAT, detail_read_at="2026-11-20T00:00:00Z")
    now = datetime(2026, 11, 20, 12, tzinfo=timezone.utc)              # within RECHECK_DAYS of the 11/12 release
    old.update(detail_read_at="2026-11-12T10:00:00Z", detail_failed_at="2026-11-20T06:00:00Z", detail_failures=1)
    assert "2026-2850" not in D.due_for_detail(st, now, 40)            # failed six hours ago: not asked again
    later = datetime(2026, 11, 21, 7, tzinfo=timezone.utc)
    assert "2026-2850" in D.due_for_detail(st, later, 40)              # past RETRY_HOURS
    old.pop("detail_failed_at")
    old.pop("detail_failures")
    assert "2026-2850" in D.due_for_detail(st, now, 40)                # never failed: the 14-day recheck as before
