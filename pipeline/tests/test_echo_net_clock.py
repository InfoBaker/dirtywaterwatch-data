"""Clock times of the reports filed through EPA's NeT-SewerOverflow (ingest/echo_sewer_overflow_events.py, module
docstring "Clock times of reports filed through EPA's own system"): every NeT report processed after EPA's reload of
2025-03-06 is dated to the day across both readings (filed, and five hours earlier), everything else read as filed;
and Jackson's reports that one of JXN Water's own records pairs with are read by the operator's time
(ingest/ms_jxn_sewer_quarterly.py clock_pairs / apply_clock, written back into the EPA feed's events file): five hours
earlier, or as filed where JXN Water gives the same minute (1391 N State St, 2026-02-19 14:16). Real Mississippi rows
(tests/fixtures/ms_epa_sobe.json, street names replaced by placeholders). No network."""
import copy
import json
from pathlib import Path

from ingest import echo_sewer_overflow_events as E
from ingest import ms_jxn_sewer_quarterly as M

FIX = Path(__file__).parent / "fixtures"
INFO = {"extract_date": "2026-11-04", "last_modified": None}


def _tables():
    doc = json.loads((FIX / "ms_epa_sobe.json").read_text())
    return {k: v for k, v in doc.items() if isinstance(v, list)}


def _kept(tables=None):
    kept, _, _ = E.build(copy.deepcopy(tables or _tables()), INFO)
    return {r["source_record_id"]: r for r in kept}


def _ours(eid, start, street, basin):
    return {"event_id": f"ms-jxn-sewer-quarterly:{eid}", "event_type": "sso", "time_precision": "minute",
            "started_at": start, "outfall_name": street, "waterbody_text": M.water_of(basin)[0],
            "raw": {"receiving_water_as_written": basin}}


def test_every_net_report_after_the_reload_is_dated_to_the_day_across_both_readings():
    kept = _kept()
    for rid, day, filed in (("MS0024295:1:1", "2026-02-07", "2026-02-07 18:57:00"),     # Jackson, too, on its own
                            ("MS0020117:1:1", "2026-01-09", "2026-01-09 21:50:00"),     # Meridian
                            ("MS0045446:10:18", "2026-06-18", "2026-06-18 23:20:00")):
        r = kept[rid]
        assert (r["started_at"], r["time_precision"]) == (day, "day"), rid
        assert r["raw"]["sewer_overflow_bypass_start_datetime"] == filed           # EPA's own text kept
        assert "no record of the operator's pairs with this one" in r["raw"]["clock_note"]
        assert r["raw"]["time_zone"] == "America/Chicago" and "clock_correction" not in r["raw"]


def test_a_filed_start_early_in_the_day_starts_the_day_before():
    t = _tables()
    ev = next(e for e in t["events"] if e["permit_identifier"] == "MS0020117")
    ev["sewer_overflow_bypass_start_datetime"], ev["sewer_overflow_bypass_end_datetime"] = \
        "2026-01-10 03:10:00", "2026-01-10 06:00:00"
    r = _kept(t)["MS0020117:1:1"]
    assert (r["started_at"], r["ended_at"], r["time_precision"]) == ("2026-01-09", "2026-01-10", "day")


def test_the_cutoff_is_the_reload_s_last_payload():
    for code, payload, dated in (("ES1", str(E.NET_RELOAD_LAST_PAYLOAD + 1), True),     # 278577516: the first after it
                                 ("ES1", str(E.NET_RELOAD_LAST_PAYLOAD), False), ("ES1", "278576835", False),
                                 ("ES1", "250000000", False), ("ES1", "", False), ("ES2", "330000000", False)):
        t = _tables()
        for ev in t["events"]:
            if ev["permit_identifier"] == "MS0020117":
                ev["electronic_submission_type_code"], ev["payload_id"] = code, payload
        r = _kept(t)["MS0020117:1:1"]
        assert r["started_at"] == ("2026-01-09" if dated else "2026-01-09T21:50:00-06:00"), (code, payload)
        assert ("clock_note" in r["raw"]) is dated
    assert E.NET_RELOAD_LAST_PAYLOAD + 1 == 278577516
    assert E.net_clock({"electronic_submission_type_code": "ES1", "payload_id": "278577516"}) == "day"
    assert E.net_clock({"electronic_submission_type_code": "ES1", "payload_id": "278577515"}) is None


def test_an_extreme_event_report_keeps_its_report_days():
    r = _kept()["MS0061191:1:1"]
    assert (r["started_at"], r["ended_at"], r["time_precision"]) == ("2026-06-20", "2026-06-23", "day")
    assert "clock_note" not in r["raw"]


def test_jxn_waters_own_times_decide_jacksons_epa_clock():
    """Review P2-1: one of the 16 Jackson pairs is the same minute (1391 N State St, 2026-02-19 14:16): that EPA report
    is read as filed, never five hours early; a +5 pair five hours earlier; an EPA report none of ours pairs with stays
    dated to the day."""
    kept = _kept()
    epa = [kept[k] for k in ("MS0024295:1:1", "MS0024295:5:1", "MS0024295:8:1", "MS0044059:10:1")]
    ours = [_ours("a", "2026-02-07T13:57:00-06:00", "4049 SAMPLE ST", "Eubanks"),
            _ours("b", "2026-02-19T14:16:00-06:00", "1391 SAMPLE ST", "Belhaven"),
            # the same street and +5 h, but another basin: not linked (link_echo), paired by address and day
            _ours("c", "2026-10-05T13:19:00-05:00", "4625 SAMPLE ST", "Lynch")]
    M.link_echo(ours, epa)
    assert ours[0]["duplicate_of"] == kept["MS0024295:1:1"]["event_id"]
    assert ours[1]["duplicate_of"] == kept["MS0024295:5:1"]["event_id"] and "duplicate_of" not in ours[2]
    pairs = M.clock_pairs(ours, epa)
    counts = M.apply_clock(epa, pairs)
    w, same, alone, addr = epa
    assert (w["started_at"], w["ended_at"], w["time_precision"]) == \
        ("2026-02-07T13:57:00-06:00", "2026-02-07T17:21:00-06:00", "minute")
    assert "five hours earlier" in w["raw"]["clock_correction"] and w["raw"]["clock_pairing"]["by"] == ["address", "link"]
    assert (same["started_at"], same["ended_at"], same["time_precision"]) == \
        ("2026-02-19T14:16:00-06:00", "2026-02-19T15:37:00-06:00", "minute")         # as filed: the caution keeps its end
    assert "same minute" in same["raw"]["clock_reading"] and "clock_correction" not in same["raw"]
    assert (alone["started_at"], alone["time_precision"]) == ("2026-03-04", "day") and "clock_note" in alone["raw"]
    assert addr["started_at"] == "2026-10-05T13:19:00-05:00" and addr["raw"]["clock_pairing"]["by"] == ["address"]
    assert counts == {"read five hours earlier": 2, "read as filed": 1, "dated to the day (no record of ours pairs)": 1}
    # every run reads EPA's text again: the same answer twice, and back to the day when the pairing goes
    before = copy.deepcopy(epa)
    M.apply_clock(epa, pairs)
    assert epa == before
    M.apply_clock(epa, {})
    assert [r["time_precision"] for r in epa] == ["day"] * 4 and not any("clock_pairing" in r["raw"] for r in epa)


def test_a_pairing_two_ways_that_disagree_decides_nothing():
    kept = _kept()
    epa = [kept["MS0024295:5:1"]]                     # filed 2026-02-19 14:16 at 1391 SAMPLE ST
    ours = [_ours("x", "2026-02-19T14:16:00-06:00", "1391 SAMPLE ST", "Belhaven"),
            _ours("y", "2026-02-19T09:16:00-06:00", "1391 SAMPLE ST", "Belhaven")]      # 5 h: two of ours, two shifts
    assert M.clock_pairs(ours, epa) == {}


def test_the_reader_writes_the_clock_back_into_the_epa_feed(tmp_path, monkeypatch):
    """run() with the EPA feed's events file: JXN Water's 151 Holly Hill Dr overflow (7/8/2026 2:27 PM, Trahon) and EPA's
    report of it filed 19:27 (MS0044059): read five hours earlier in the EPA file, the reading in its meta."""
    pages = json.loads((FIX / "ms_jxn_sewer_pages.json").read_text())
    rep = M.parse_report(pages["q3_2026"])
    url = "https://jxnwater.com/wp-content/uploads/2026/10/Q3-2026-Sewer-Quarterly-Report-FINAL.pdf"
    now = "2026-11-29T12:00:00Z"
    rep.update(url=url, read_at=now)
    st = tmp_path / "st.json"
    st.write_text(json.dumps({"reports": {url: rep}, "index_reports": {url: {"guess": "2026Q3"}}, "index_read_at": now}))
    t = _tables()
    ev = next(e for e in t["events"] if e["sewer_overflow_bypass_event_key"] == "27849")
    ev.update(sewer_overflow_bypass_description_text="100 HOLLY HILL DR - 222427",
              sewer_overflow_bypass_start_datetime="2026-07-08 19:27:00",
              sewer_overflow_bypass_end_datetime="2026-07-10 22:30:00")
    epa_file = tmp_path / "echo.json"
    epa_file.write_text(json.dumps({"source_id": E.SOURCE_ID, "ok": True, "meta": {}, "records": list(_kept(t).values())}))
    monkeypatch.setattr(M, "ECHO_EVENTS", epa_file)
    places = {"Trahon Creek": {"slugs": ["trahon-creek-ms"], "why": "the record of that name in the area"}}

    def no_fetch(u):
        raise AssertionError(f"nothing is fetched: {u}")
    assert M.run(now, st, tmp_path / "ev.json", get=no_fetch, places=places) == 0
    doc = json.loads(epa_file.read_text())
    holly = next(r for r in doc["records"] if r["source_record_id"] == "MS0044059:10:1")
    assert (holly["started_at"], holly["ended_at"], holly["time_precision"]) == \
        ("2026-07-08T14:27:00-05:00", "2026-07-10T17:30:00-05:00", "minute")
    assert holly["raw"]["sewer_overflow_bypass_start_datetime"] == "2026-07-08 19:27:00"
    assert doc["meta"]["jxn_clock"]["read five hours earlier"] == 1
    assert doc["meta"]["jxn_clock"]["dated to the day (no record of ours pairs)"] == 3
    other = next(r for r in doc["records"] if r["source_record_id"] == "MS0020117:1:1")
    assert other["time_precision"] == "day"                                         # another operator: untouched
    ours = json.loads((tmp_path / "ev.json").read_text())
    assert ours["meta"]["echo_clock"]["read five hours earlier"] == 1
    assert any(r.get("duplicate_of") == holly["event_id"] for r in ours["records"])
