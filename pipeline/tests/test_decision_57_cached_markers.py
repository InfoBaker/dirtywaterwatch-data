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
