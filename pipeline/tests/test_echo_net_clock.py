"""Clock times of the reports filed through EPA's NeT-SewerOverflow (ingest/echo_sewer_overflow_events.py, module
docstring "Clock times of reports filed through EPA's own system"): Jackson's reports read five hours earlier (the
operator's own records establish it), every other NeT report processed after EPA's reload of 2025-03-06 dated to the
day across both readings, and everything else read as filed. Real Mississippi rows (tests/fixtures/ms_epa_sobe.json).
No network."""
import copy
import json
from pathlib import Path

from ingest import echo_sewer_overflow_events as E
from ingest import ms_jxn_sewer_quarterly as M

FIX = Path(__file__).parent / "fixtures" / "ms_epa_sobe.json"
INFO = {"extract_date": "2026-11-04", "last_modified": None}


def _tables():
    doc = json.loads(FIX.read_text())
    return {k: v for k, v in doc.items() if isinstance(v, list)}


def _kept(tables=None):
    kept, _, _ = E.build(copy.deepcopy(tables or _tables()), INFO)
    return {r["source_record_id"]: r for r in kept}


def test_jacksons_reports_are_read_five_hours_earlier_winter_and_summer():
    kept = _kept()
    w = kept["MS0024295:1:1"]           # JXN Water: 2/7/2026 1:57 PM; EPA's table 2026-02-07 18:57
    assert w["started_at"] == "2026-02-07T13:57:00-06:00" and w["time_precision"] == "minute"
    assert w["ended_at"] == "2026-02-07T17:21:00-06:00"
    assert w["raw"]["sewer_overflow_bypass_start_datetime"] == "2026-02-07 18:57:00"     # EPA's own text kept
    assert w["raw"]["sewer_overflow_bypass_end_datetime"] == "2026-02-07 22:21:00"
    assert "15 are exactly 5 hours later" in w["raw"]["clock_correction"] and "clock_note" not in w["raw"]
    s = kept["MS0044059:10:1"]          # daylight time: the same five hours
    assert s["raw"]["sewer_overflow_bypass_start_datetime"] == "2026-10-05 18:19:00"
    assert s["started_at"] == "2026-10-05T13:19:00-05:00"


def test_another_net_report_after_the_reload_is_dated_to_the_day_across_both_readings():
    kept = _kept()
    r = kept["MS0020117:1:1"]           # Meridian, filed 2026-01-09 21:50 (payload 310507807)
    assert r["time_precision"] == "day"
    assert r["started_at"] == "2026-01-09"                 # 16:50 or 21:50: both on the 9th
    assert r["raw"]["sewer_overflow_bypass_start_datetime"] == "2026-01-09 21:50:00"
    assert "not established for this one" in r["raw"]["clock_note"] and "clock_correction" not in r["raw"]
    assert r["raw"]["time_zone"] == "America/Chicago"      # a day carries the zone it is a day of
    e = kept["MS0045446:10:18"]         # filed 2026-06-18 23:20
    assert e["started_at"] == "2026-06-18" and e["time_precision"] == "day"


def test_a_filed_start_early_in_the_day_starts_the_day_before():
    t = _tables()
    ev = next(e for e in t["events"] if e["permit_identifier"] == "MS0020117")
    ev["sewer_overflow_bypass_start_datetime"], ev["sewer_overflow_bypass_end_datetime"] = \
        "2026-01-10 03:10:00", "2026-01-10 06:00:00"
    r = _kept(t)["MS0020117:1:1"]
    assert (r["started_at"], r["ended_at"], r["time_precision"]) == ("2026-01-09", "2026-01-10", "day")


def test_state_systems_the_reload_and_earlier_reports_are_read_as_filed():
    for code, payload in (("ES2", "330000000"), ("ES1", str(E.NET_RELOAD_LAST_PAYLOAD)), ("ES1", "278576835"),
                          ("ES1", "250000000"), ("ES1", "")):
        t = _tables()
        for ev in t["events"]:
            if ev["permit_identifier"] in ("MS0020117", "MS0024295"):
                ev["electronic_submission_type_code"], ev["payload_id"] = code, payload
        kept = _kept(t)
        assert kept["MS0020117:1:1"]["started_at"] == "2026-01-09T21:50:00-06:00", (code, payload)
        assert kept["MS0020117:1:1"]["time_precision"] == "minute"
        assert kept["MS0024295:1:1"]["started_at"] == "2026-02-07T18:57:00-06:00", (code, payload)
        assert not {"clock_note", "clock_correction"} & set(kept["MS0024295:1:1"]["raw"])


def test_an_extreme_event_report_keeps_its_report_days():
    r = _kept()["MS0061191:1:1"]
    assert (r["started_at"], r["ended_at"], r["time_precision"]) == ("2026-06-20", "2026-06-23", "day")
    assert "clock_note" not in r["raw"]


def test_net_clock_by_submission_and_payload():
    ev = {"electronic_submission_type_code": "ES1", "payload_id": "301692717"}
    assert E.net_clock(ev, "MS0024295") == "shift" and E.net_clock(ev, "MS0020117") == "day"
    assert E.net_clock({**ev, "payload_id": "278577515"}, "MS0024295") is None
    assert E.net_clock({**ev, "electronic_submission_type_code": "ES2"}, "MS0024295") is None
    assert set(E.NET_SHIFT_ESTABLISHED) == set(M.PERMITS)


def test_jxn_links_to_epa_rows_by_epas_own_time_after_the_correction():
    """The consent-decree reader pairs on EPA's time as filed (0 or +5 hours, basin agreeing), so the reading of EPA's
    record five hours earlier changes no link."""
    kept = _kept()
    epa = kept["MS0024295:1:1"]          # 4049 N WEST ST, EUBANKS, filed 18:57, read 13:57
    assert epa["started_at"] == "2026-02-07T13:57:00-06:00"
    ours = {"event_id": "ms-jxn-sewer-quarterly:x", "event_type": "sso", "time_precision": "minute",
            "started_at": "2026-02-07T13:57:00-06:00", "waterbody_text": "Eubanks Creek",
            "raw": {"receiving_water_as_written": "Eubanks"}}
    counts = M.link_echo([ours], [epa])
    assert ours.get("duplicate_of") == epa["event_id"] and counts["linked at +5 h"] == 1
    late = dict(ours, raw={"receiving_water_as_written": "Eubanks"}, started_at="2026-02-07T08:57:00-06:00")
    late.pop("duplicate_of", None)
    assert not M.link_echo([late], [epa]) and "duplicate_of" not in late     # the corrected time minus 5 h: no link
