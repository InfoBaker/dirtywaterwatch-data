"""JXN Water's quarterly sewer reports for Jackson, Mississippi (ingest/ms_jxn_sewer_quarterly.py).

Fixture ms_jxn_sewer_pages.json: the text pypdf reads from real reports, trimmed to what the tests need, every house
number replaced by 100 (street names and the report's words otherwise as written): the Q3 2026 cover and Appendix A
tables (July and August), the Q1 2024 cover and bypass page, part of the Q1 2025 February table (TRUE/FALSE in the
Reached column), two Q3 2025 private-lateral rows (a duration pypdf breaks as "1. 1") and the Q4 2025 cover ("Dec
ember").
"""
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ingest import ms_jxn_sewer_quarterly as M

FIX = Path(__file__).parent / "fixtures"
P = json.loads((FIX / "ms_jxn_sewer_pages.json").read_text())
URL = "https://jxnwater.com/wp-content/uploads/2026/10/Q3-2026-Sewer-Quarterly-Report-FINAL.pdf"
PLACES = {"Eubanks Creek": {"slugs": ["eubanks-creek-ms"], "why": "the record of that name in the area"},
          "Trahon Creek": {"slugs": ["trahon-creek-ms"], "why": "the record of that name in the area"},
          "Hanging Moss Creek": {"slugs": ["hanging-moss-creek-ms"], "why": "the record of that name in the area"},
          "Hardy Creek": {"slugs": ["hardy-creek-ms"], "why": "the record of that name in the area"},
          "Town Creek": {"slugs": [], "why": "no record of that name in the area"},
          "Lynch Creek": {"slugs": ["lynch-creek-ms"], "why": "the record of that name in the area"}}


def state_of(*keys, url=URL):
    st = {"reports": {}}
    for i, k in enumerate(keys):
        rep = M.parse_report(P[k])
        u = url if i == 0 else f"{url}?{k}"
        rep.update(url=u, read_at="2026-11-29T12:00:00Z")
        st["reports"][u] = rep
    return st


def recs(*keys, echo=None):
    out, _ = M.build(state_of(*keys), echo=echo or [], places=PLACES)
    return out


def by_loc(records, loc, date=None):
    return [r for r in records if r["outfall_name"] == loc and (date is None or str(r["started_at"]).startswith(date))]


def test_cover_quarter_and_date():
    assert M.cover(P["q3_2026"]) == {"quarter": "2026Q3", "period": ["2026-07-01", "2026-09-30"], "published": "2026-10-31"}
    assert M.cover(P["q4_2025_cover"])["quarter"] == "2025Q4"           # "Dec ember 31, 202 5"
    with pytest.raises(M.ReadError):
        M.cover(["Quarterly Status Report"])


def test_rows_tables_and_footnote():
    rep = M.parse_report(P["q3_2026"])
    assert len(rep["rows"]) == 25 and rep["not_read"] == {}
    kinds = {(r["month"], r["kind"]) for r in rep["rows"]}
    assert ("2026-07", "collapse") in kinds and ("2026-08", "pump_station") in kinds
    assert rep["notes"]["*"].endswith("flows back into the collection system.")
    pump = [r for r in rep["rows"] if r["kind"] == "pump_station"]
    assert {r["source"] for r in pump} == {"Lift Station", "Force Main"} and all(r["water"] == "N/A" for r in pump)


def test_overflow_across_months_is_one_record():
    r = recs("q3_2026")
    liv = by_loc(r, "LIVINGSTON ST")
    assert len(liv) == 1 and liv[0]["status"] == "ongoing"
    assert liv[0]["started_at"] == "2025-10-15T13:01:00-05:00" and liv[0]["time_precision"] == "minute"
    assert liv[0]["volume_gal"] == 310000 and liv[0]["ended_at"] is None
    # the Frontage Road collapse is listed in July and August: one record, two month figures, no total
    fr = by_loc(r, "100 W FRONTAGE RD")
    assert len(fr) == 1 and fr[0]["volume_gal"] is None
    assert [m["month"] for m in fr[0]["raw"]["months"]] == ["2026-07", "2026-08"]
    assert "9,299,997 gallons in July 2026; 9,299,997 gallons in August 2026" in fr[0]["volume_text"]
    assert fr[0]["raw"]["reached_water"] is False and fr[0]["raw"]["status_mark"] == "*"
    assert fr[0]["raw"]["mark_note"].startswith("Although the pipe is still collapsed")


def test_a_later_report_corrects_its_month_and_status():
    st = state_of("q3_2026")
    rep = json.loads(json.dumps(next(iter(st["reports"].values()))))
    row = next(x for x in rep["rows"] if x["location"] == "100 GLENWAY DR" and x["date"] == "7/29/26")
    aug = dict(row, month="2026-08", status="Stopped", status_as_written="SSO Stopped", duration_days="9.50",
               volume="19,000")
    newer = dict(rep, quarter="2026Q4", url=URL + "?q4", rows=[aug], published="2027-01-31")
    st["reports"][newer["url"]] = newer
    out, _ = M.build(st, echo=[], places=PLACES)
    g = [x for x in by_loc(out, "100 GLENWAY DR") if x["started_at"].startswith("2026-07-29")]
    assert len(g) == 1 and g[0]["status"] == "ended" and g[0]["ended_at"] is None
    assert [m["month"] for m in g[0]["raw"]["months"]] == ["2026-07", "2026-08"]
    assert g[0]["published_at"] == "2026-10-31" and g[0]["source_updated_at"] == "2027-01-31"
    # an older report read later never replaces the newer report's row for a month
    older = dict(rep, quarter="2026Q2", url=URL + "?q2", read_at="2026-12-01T00:00:00Z",
                 rows=[dict(aug, volume="1", status="Ongoing", status_as_written="SSO Ongoing")])
    st["reports"][older["url"]] = older
    out, _ = M.build(st, echo=[], places=PLACES)
    g = [x for x in by_loc(out, "100 GLENWAY DR") if x["started_at"].startswith("2026-07-29")][0]
    assert g["status"] == "ended" and g["raw"]["months"][1]["volume_gal_as_written"] == "19,000"


def test_basin_names_placement_and_reached_flag():
    r = recs("q3_2026")
    eub = by_loc(r, "100 MELWOOD PL")[0]
    assert eub["waterbody_text"] == "Eubanks Creek" and eub["water_slugs"] == ["eubanks-creek-ms"]
    assert eub["water_match"] == "inferred" and eub["raw"]["receiving_water_as_written"] == "Eubanks"
    assert "we read it as Eubanks Creek" in eub["raw"]["receiving_water_reading"]
    # Town Creek: the two Mississippi records of that name lie far from Jackson: listed, never placed there
    liv = by_loc(r, "LIVINGSTON ST")[0]
    assert liv["water_slugs"] == [] and liv["raw"]["_placement"] == "listed_only"
    assert "Town Creek in Jackson" in liv["raw"]["_placement_reason"]
    # a basin with no water of its name is listed as written
    east = by_loc(r, "100 EASTOVER DR", "2026-07-11")[0]
    assert east["waterbody_text"] == "Eastover" and east["raw"]["_placement"] == "listed_only"
    # Reached No: the named water is kept, no colour (the build reads reached_water false)
    hardy = by_loc(r, "100 FLOWERS DR")[0]
    assert hardy["raw"]["reached_water"] is False and hardy["raw"]["_placement"] == "named_water_only"
    from build.status import no_water_flag
    assert no_water_flag(hardy) and not no_water_flag(eub)
    pump = by_loc(r, "100 TRUMAN ST")[0]
    assert pump["waterbody_text"] is None and pump["water_slugs"] == []


def test_true_false_reached_and_broken_decimal():
    r = recs("q1_2025")
    assert by_loc(r, "100 BRANCH ST")[0]["raw"]["reached_water"] is True
    assert by_loc(r, "100 CAHILL DR")[0]["raw"]["reached_water"] is False
    w = recs("q3_2025")
    woody = by_loc(w, "100 WOODY")[0]
    assert woody["raw"]["months"][0]["duration_days_as_written"] == "1.1" and woody["volume_gal"] == 318
    assert woody["discharger_id"] is None and "Privately owned" in woody["discharger_name"]
    assert "not responsible" in woody["raw"]["ownership_note"]


def test_bypass_rows():
    st = state_of("q1_2024_bypass")
    out, _ = M.build(st, echo=[], places={})
    b = [x for x in out if x["event_type"] == "bypass"]
    assert len(b) == 4 and all(x["npdes_permit"] == M.SAVANNA_PERMIT for x in b)
    big = next(x for x in b if x["started_at"].startswith("2024-03-08"))
    assert big["volume_gal"] == 738060000 and big["volume_text"] == "738.06 million gallons (estimated)"
    assert big["started_at"] == "2024-03-08T09:27:00-06:00" and big["status"] == "unknown"
    assert big["raw"]["cause"] == "High Flow and High River (above flood stage)"
    assert big["raw"]["duration_days_as_written"] == "11"


def test_times_midnight_24_hour_and_clock_change():
    st, prec, note = M.start_of({"date": "1/20/24", "time": "12:00", "ampm": "AM"})
    assert (st, prec) == ("2024-01-20", "day") and "12:00 AM" in note
    st, prec, _ = M.start_of({"date": "3/26/2024", "time": "16:34", "ampm": None})
    assert (st, prec) == ("2024-03-26T16:34:00-05:00", "minute")
    assert M.start_of({"date": "3/26/2024", "time": "4:34", "ampm": None})[1] == "day"
    assert M.start_of({"date": "3/8/26", "time": "2:30", "ampm": "AM"})[1] == "day"      # the spring gap


def test_identity_keeps_house_numbers_and_ignores_direction_letters():
    a = M.base_id({"date": "8/13/26", "time": "4:48", "ampm": "PM", "location": "904 E FORTIFICATION ST", "source": "Cleanout"})
    b = M.base_id({"date": "8/13/26", "time": "4:48", "ampm": "PM", "location": "824 E FORTIFICATION ST", "source": "Cleanout"})
    assert a != b
    c = M.base_id({"date": "3/17/25", "time": "9:08", "ampm": "AM", "location": "6103 W. FRONTAGE ROAD", "source": "Manhole"})
    d = M.base_id({"date": "3/17/25", "time": "9:08", "ampm": "AM", "location": "6103 FRONTAGE RD", "source": "Manhole"})
    assert c == d


def test_link_echo_to_the_minute_or_five_hours_later():
    """EPA's table gives Jackson's reports five hours ahead of JXN Water's own times (25 of the 28 pairs found on
    2026-11-29, winter and summer alike; 3 to the minute): a record links at either, to the minute, with the same basin."""
    r = recs("q3_2026")
    echo = [{"event_id": "echo-sewer-overflow:x", "npdes_permit": "MS0024295", "event_type": "sso",
             "started_at": "2026-07-24T12:31:00", "waterbody_text": "EUBANKS"},          # 7:31 AM + 5 h
            {"event_id": "echo-sewer-overflow:y", "npdes_permit": "MS0024295", "event_type": "sso",
             "started_at": "2026-07-01T16:13:00", "waterbody_text": None},              # 4:13 PM, to the minute
            {"event_id": "echo-sewer-overflow:z", "npdes_permit": "MS0099999", "event_type": "sso",
             "started_at": "2026-07-08T19:27:00"}]                                      # another permit
    links = M.link_echo(r, echo)
    assert links == {"linked at +5 h": 1, "linked": 1}
    mel = by_loc(r, "100 MELWOOD PL")[0]
    assert mel["duplicate_of"] == "echo-sewer-overflow:x" and "5 hours later" in mel["raw"]["_duplicate_basis"]
    assert by_loc(r, "SYCAMORE DR")[0]["duplicate_of"] == "echo-sewer-overflow:y"
    assert by_loc(r, "100 HOLLY HILL DR")[0]["duplicate_of"] is None
    # a different basin, a time 52 minutes off, or two EPA reports at the time: no link
    r2 = recs("q3_2026")
    assert M.link_echo(r2, [dict(echo[0], waterbody_text="PURPLE")]) == {}
    assert M.link_echo(r2, [dict(echo[0], started_at="2026-07-24T13:23:00")]) == {}
    two = [echo[0], dict(echo[0], event_id="echo-sewer-overflow:w")]
    assert M.link_echo(r2, two)["not linked: several EPA reports at that time"] == 1


# ---------------------------------------------------------------- the index and the run

INDEX_HTML = (
    '<h5>Sewer</h5><a href="https://jxnwater.com/wp-content/uploads/2026/02/Q4-2025-Sewer-Quarterly-Report-FINAL-01.28.2026.pdf">'
    'October to December</a><a href="https://jxnwater.com/wp-content/uploads/2024/08/Quarterly-Sewer-Report-Final-Draft.pdf">'
    'April to June</a><a href="https://jxnwater.com/wp-content/uploads/2023/10/September-30-2023-Sewer-Stipulated-Order-ENTERED.pdf">'
    'Order</a><a href="https://jxnwater.com/wp-content/uploads/2025/10/Q3-2025-Water-Report.pdf">Water</a>')
HOME_HTML = f'<a href="{URL}">2026 Q3 Quarterly Report</a>'


def test_index_lists_sewer_reports_only():
    links = M.report_links([(M.INDEXES[0], INDEX_HTML), (M.INDEXES[1], HOME_HTML)])
    assert set(links) == {URL, "https://jxnwater.com/wp-content/uploads/2026/02/Q4-2025-Sewer-Quarterly-Report-FINAL-01.28.2026.pdf",
                          "https://jxnwater.com/wp-content/uploads/2024/08/Quarterly-Sewer-Report-Final-Draft.pdf"}
    assert links[URL]["guess"] == "2026Q3"
    # a cache-busting parameter does not make a second report
    again = M.report_links([(M.INDEXES[1], f'<a href="{URL}?v=2">2026 Q3</a>')])
    assert list(again) == [URL]
    assert links["https://jxnwater.com/wp-content/uploads/2024/08/Quarterly-Sewer-Report-Final-Draft.pdf"]["guess"] == "2024Q2"


class Resp:
    def __init__(self, text=None, content=None, status=200):
        self.text, self.content, self.status_code = text, content, status

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code), response=self)


def _fake(monkeypatch):
    monkeypatch.setattr(M.C, "pdf_pages", lambda content: (P[content.decode()], 0))


def test_run_cadence_pending_and_lost_state(tmp_path, monkeypatch):
    _fake(monkeypatch)
    calls = []

    def get(u):
        calls.append(u)
        if u == M.INDEXES[0]:
            return Resp(text=INDEX_HTML)
        if u == M.INDEXES[1]:
            return Resp(text=HOME_HTML)
        if u == URL:
            return Resp(content=b"q3_2026")
        return Resp(status=503)
    out, st = tmp_path / "ev.json", tmp_path / "st.json"
    assert M.run("2026-11-29T12:00:00Z", st, out, get=get, echo=[], places=PLACES) == 0
    doc = json.loads(out.read_text())
    assert doc["ok"] and doc["count"] == 24 and doc["meta"]["registry_ids"] == ["ms-jxn-water"]
    assert list(doc["meta"]["pending"]) == ["https://jxnwater.com/wp-content/uploads/2026/02/Q4-2025-Sewer-Quarterly-Report-FINAL-01.28.2026.pdf"]
    assert "Quarterly-Sewer-Report-Final-Draft.pdf" not in " ".join(calls)        # 2024 Q2: only with --backfill
    # an hour later: no index read, no report fetched (the pending one waits a day)
    calls.clear()
    M.run("2026-11-29T13:00:00Z", st, out, get=get, echo=[], places=PLACES)
    assert calls == []
    calls.clear()
    M.run("2026-11-30T13:00:00Z", st, out, get=get, echo=[], places=PLACES)
    assert calls[:2] == M.INDEXES and calls[2:] == ["https://jxnwater.com/wp-content/uploads/2026/02/Q4-2025-Sewer-Quarterly-Report-FINAL-01.28.2026.pdf"]
    # a lost state never drops the records already written
    st.unlink()
    assert M.run("2026-12-01T13:00:00Z", st, out, get=lambda u: Resp(status=503) if u == URL else get(u),
                 echo=[], places=PLACES) == 0
    assert json.loads(out.read_text())["count"] == 24


def test_index_failure_is_unhealthy_and_keeps_records(tmp_path, monkeypatch):
    _fake(monkeypatch)
    ok = lambda u: Resp(text=HOME_HTML) if u in M.INDEXES else Resp(content=b"q3_2026")
    out, st = tmp_path / "ev.json", tmp_path / "st.json"
    M.run("2026-11-29T12:00:00Z", st, out, get=ok, echo=[], places=PLACES)
    assert M.run("2026-11-29T19:00:00Z", st, out, get=lambda u: Resp(status=403), echo=[], places=PLACES) == 1
    doc = json.loads(out.read_text())
    assert doc["ok"] is False and doc["count"] == 24


def test_failed_report_reason_never_carries_exception_text(tmp_path, monkeypatch):
    def boom(content):
        raise ValueError("100 SECRET ST someone@example.com")
    monkeypatch.setattr(M.C, "pdf_pages", boom)
    get = lambda u: Resp(text=HOME_HTML) if u in M.INDEXES else Resp(content=b"x")
    out, st = tmp_path / "ev.json", tmp_path / "st.json"
    M.run("2026-11-29T12:00:00Z", st, out, get=get, echo=[], places=PLACES)
    text = out.read_text() + st.read_text()
    assert "example.com" not in text and "SECRET" not in text
    assert json.loads(out.read_text())["meta"]["pending"][URL]["reason"] == "the report could not be read (ValueError)"


def test_status_intervals():
    """A day-only stopped overflow with no end gets the site's 72-hour caution once the source is registered in
    data/rules.json unresolved.day_start_caution (W/shared-files.patch); a minute start with no end stays on the
    unknown-status rule, never past 30 days from its start."""
    from build import status as S
    rules = S.load_rules() if hasattr(S, "load_rules") else json.loads((Path(__file__).parents[2] / "data" / "rules.json").read_text())
    rules = json.loads(json.dumps(rules))
    rules["unresolved"]["day_start_caution"]["sources"].append(M.SOURCE_ID)
    st = state_of("q3_2026")
    rep = next(iter(st["reports"].values()))
    rep["rows"].append(dict(rep["rows"][1], date="9/20/26", time="12:00", ampm="AM", location="100 MIDNIGHT ST"))
    out, _ = M.build(st, echo=[], places=PLACES)
    day = by_loc(out, "100 MIDNIGHT ST")[0]
    assert day["time_precision"] == "day" and day["status"] == "ended"
    ivs = S._event_intervals(day, "MS", datetime(2026, 9, 21, 12, tzinfo=UTC), None, rules)
    assert ivs[0]["rule"] == "day_start_caution"
    assert S.parse_time(ivs[0]["start"]) == datetime(2026, 9, 20, 5, tzinfo=UTC)       # midnight, Central time
    assert S.parse_time(ivs[0]["end"]) == datetime(2026, 9, 23, 5, tzinfo=UTC)
    minute = by_loc(out, "SYCAMORE DR")[0]
    ivs = S._event_intervals(minute, "MS", datetime(2026, 11, 29, 12, tzinfo=UTC), None, rules)
    coloured = [iv for iv in ivs if iv["rule"] not in ("end_never_reported",)]
    assert all(S.parse_time(iv["end"]) <= datetime(2026, 7, 31, 21, 13, tzinfo=UTC) for iv in coloured)
