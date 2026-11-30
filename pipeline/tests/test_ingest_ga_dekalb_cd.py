"""DeKalb County, Georgia's consent-decree quarterly SSO reports (ingest/ga_dekalb_cd_quarterly.py).

Fixture ga_dekalb_cd_pages.json: the text pypdf reads from real reports, trimmed, every house number replaced by 100
(street names, cities, manhole ids and the County's words otherwise as written): the Q3 2026 title page, the first
rows of its Spills, Overflows, Building Backups and Lateral-Related tables; a Q2 2026 row with TBD cells; a Q1 2024 row
whose revised date has no closing parenthesis; two Q4 2024 rows whose restoration dates come before the dates
reported (as the County printed them).
"""
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ingest import ga_dekalb_cd_quarterly as G

FIX = Path(__file__).parent / "fixtures"
P = json.loads((FIX / "ga_dekalb_cd_pages.json").read_text())
PLACES = {"North Fork Peachtree Creek": {"slugs": ["north-fork-peachtree-creek-ga"], "why": "the record of that name in the area"},
          "South Fork Peachtree Creek": {"slugs": ["south-fork-peachtree-creek-ga"], "why": "the record of that name in the area"},
          "Shoal Creek": {"slugs": ["shoal-creek-candler-mcafee-ga"], "why": "the record of that name in the area"},
          "Ball Mill Creek": {"slugs": ["ball-mill-creek-ga"], "why": "the record of that name in the area"},
          "Nancy Creek": {"slugs": ["nancy-creek-ga"], "why": "the record of that name in the area"},
          "Crockett Creek": {"slugs": [], "why": "no record of that name in the area"}}


def state_of(**quarters):
    st = {"reports": {}}
    for q, key in quarters.items():
        q = q.lstrip("q")
        rep = G.parse_report(P[key])
        per = G.period_of(q)
        rep.update(quarter=q, period=per, published=G.published_of(P[key], per), url=f"https://dekalbcountyga.gov/{q}.pdf",
                   read_at="2026-11-29T12:00:00Z", sha256="x")
        st["reports"][q] = rep
    return st


def recs(**quarters):
    out, _ = G.build(state_of(**quarters), epd=[], places=PLACES)
    return {r["source_record_id"]: r for r in out}


def test_index_quarterly_reports_only():
    page = ('<a href="/sites/default/files/2026-11/DeKalb_3Q2026%20Quarterly%20Report%20with%20signed%20certification.pdf">'
            'DeKalb County 2026 3rd Quarterly Report</a>'
            '<a href="/sites/default/files/2026-04/DeKalb%20County%20Q3%20Quarterly%20Report%202019.pdf">DeKalb County 2019 3rd '
            'Quarterly Report</a><a href="/sites/default/files/2026-04/2016_1QtrReport.pdf">1st Quarter Report 2016</a>'
            '<a href="/sites/default/files/2026-04/x.pdf">2025 Semi-Annual Report (July - December)</a>'
            '<a href="/sites/default/files/2026-04/y.pdf">DeKalb County 2013 Combined Quarterly Reports</a>')
    links = G.report_links(page)
    assert set(links) == {"2026Q3", "2019Q3", "2016Q1"}
    assert links["2026Q3"]["url"].startswith("https://dekalbcountyga.gov/sites/default/files/2026-11/DeKalb_3Q2026")


def test_tables_counted_and_rows_read():
    rep = G.parse_report(P["q3_2026"])
    assert rep["counts"] == {"spill": 8, "overflow": 4, "backup": 2, "lateral": 2} and rep["not_read"] == {}
    assert {r["kind"] for r in rep["rows"]} == {"spill", "overflow"}
    assert G.published_of(P["q3_2026"], G.period_of("2026Q3")) == "2026-10-30"
    with pytest.raises(G.ReadError):
        G.parse_report(["Table 1. September 22, 2025 PFL Sites Adequate Fix Dates"])


def test_spill_record_times_volume_and_water():
    r = recs(q2026Q3="q3_2026")
    s86 = r["spill:2026:86"]
    assert s86["started_at"] == "2026-07-05T20:00:00-04:00" and s86["time_precision"] == "minute"   # the revised time
    assert s86["raw"]["start_is_upper_bound"] is True and "revised" in s86["raw"]["start_kind"]
    assert s86["raw"]["reported_to_dwm_as_written"] == "7/6/2026 9:18"
    assert s86["ended_at"] == "2026-07-06T09:18:00-04:00" and s86["status"] == "ended"
    assert s86["volume_gal"] == 706 and s86["estimate_flag"] == "estimated"
    assert s86["waterbody_text"] == "unnamed tributary of Shoal Creek"
    assert s86["water_slugs"] == ["shoal-creek-candler-mcafee-ga"] and s86["water_match"] == "inferred"
    assert s86["outfall_name"] == "100 South Columbia Drive, Decatur" and s86["outfall_id"] == "234-S145"
    assert s86["raw"]["notice_24h_to_epd"] == "7/6/2026" and s86["raw"]["letter_5day_to_epd"] == "7/10/2026"
    s89 = r["spill:2026:89"]
    assert s89["volume_gal"] == 122500 and s89["raw"]["major_spill"] == "Y" and s89["raw"]["cause"] == "CRK BRK"
    crockett = r["spill:2026:90"]
    assert crockett["water_slugs"] == [] and crockett["raw"]["_placement"] == "listed_only"
    assert "Crockett Creek in DeKalb County" in crockett["raw"]["_placement_reason"]


def test_overflows_reach_no_water():
    r = recs(q2026Q3="q3_2026")
    o = r["overflow:2026:28"]
    assert o["raw"]["reached_water"] is False and o["waterbody_text"] is None and o["water_slugs"] == []
    assert o["ended_at"] == "2026-07-12T14:00:00-04:00" and o["volume_gal"] == 500
    from build.status import no_water_flag
    assert no_water_flag(o) and not no_water_flag(r["spill:2026:86"])


def test_tbd_cells_give_no_figure_and_no_end():
    r = recs(q2026Q2="q2_2026_tbd")
    s = r["spill:2026:841"]
    assert s["volume_gal"] is None and s["volume_text"] is None and s["ended_at"] is None and s["status"] == "unknown"
    assert "do not read" in s["raw"]["end_note"]


def test_revised_date_without_its_closing_mark():
    s = recs(q2024Q1="q1_2024_revised")["spill:2024:56"]
    assert s["started_at"] == "2024-02-12T09:30:00-05:00" and s["volume_gal"] == 277543
    assert s["ended_at"] == "2024-02-13T01:15:00-05:00" and s["waterbody_text"] == "Shoal Creek"


def test_restoration_before_the_date_reported_gives_no_end():
    r = recs(q2024Q4="q4_2024_shifted")
    s = r["spill:2024:364"]
    assert s["ended_at"] is None and s["status"] == "unknown"
    assert s["raw"]["restoration_as_written"] == "12/20/2024 15:30"


def test_a_row_a_newer_report_repeats_is_one_record():
    st = state_of(q2026Q3="q3_2026")
    rep = json.loads(json.dumps(st["reports"]["2026Q3"]))
    row = next(x for x in rep["rows"] if x["no"] == "85")
    st["reports"]["2026Q4"] = dict(rep, quarter="2026Q4", rows=[dict(row, gallons="2,400")], url="u4")
    out, _ = G.build(st, epd=[], places=PLACES)
    s = [x for x in out if x["source_record_id"] == "spill:2026:85"]
    assert len(s) == 1 and s[0]["volume_gal"] == 2400


def test_link_epd_same_day_and_street():
    out, _ = G.build(state_of(q2026Q3="q3_2026"), epd=[], places=PLACES)
    epd = [{"event_id": "ga-epd-spills:a", "npdes_permit": "GA0024147", "discharger_id": "ga-dekalb-dwm",
            "started_at": "2026-07-05", "outfall_name": "100 SOUTH COLUMBIA DR", "waterbody_text": "Shoal Creek"},
           {"event_id": "ga-epd-spills:b", "npdes_permit": "GA0099999", "started_at": "2026-07-01",
            "outfall_name": "100 Shallowford Road"}]
    links = G.link_epd(out, epd)
    by = {r["source_record_id"]: r for r in out}
    assert links["linked"] == 1 and by["spill:2026:86"]["duplicate_of"] == "ga-epd-spills:a"
    assert by["spill:2026:85"]["duplicate_of"] is None
    # the same street twice on one day (spills 90 and 92 on North Decatur Road are different days): two EPD rows of
    # one day and street are never linked
    out2, _ = G.build(state_of(q2026Q3="q3_2026"), epd=[], places=PLACES)
    two = [dict(epd[0], event_id="e1", started_at="2026-07-18", outfall_name="North Decatur Road", waterbody_text=None),
           dict(epd[0], event_id="e2", started_at="2026-07-18", outfall_name="North Decatur Road", waterbody_text=None)]
    assert G.link_epd(out2, two)["not linked: several reports of one day and street"] >= 1


class Resp:
    def __init__(self, text=None, content=None, status=200):
        self.text, self.content, self.status_code = text, content, status

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code), response=self)


INDEX = ('<a href="/sites/default/files/2026-11/q3.pdf">DeKalb County 2026 3rd Quarterly Report</a>'
         '<a href="/sites/default/files/2026-11/q2.pdf">DeKalb County 2026 2nd Quarterly Report</a>'
         '<a href="/sites/default/files/2026-04/q1.pdf">DeKalb County 2023 1st Quarterly Report</a>')


def test_run_cadence_and_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(G.C, "pdf_pages", lambda content: (P[content.decode()], 0))
    calls = []

    def get(u):
        calls.append(u)
        if u == G.INDEX:
            return Resp(text=INDEX)
        if u.endswith("q3.pdf"):
            return Resp(content=b"q3_2026")
        return Resp(status=503)
    out, st = tmp_path / "ev.json", tmp_path / "st.json"
    assert G.run("2026-11-29T12:00:00Z", st, out, get=get, epd=[], places=PLACES) == 0
    doc = json.loads(out.read_text())
    assert doc["ok"] and doc["count"] == 12 and list(doc["meta"]["pending"]) == ["2026Q2"]
    assert not any(u.endswith("q1.pdf") for u in calls)          # before BACKFILL_FROM
    calls.clear()
    G.run("2026-11-29T14:00:00Z", st, out, get=get, epd=[], places=PLACES)
    assert calls == []                                            # no index read, the pending report waits a day
    calls.clear()
    G.run("2026-11-30T14:00:00Z", st, out, get=get, epd=[], places=PLACES)
    assert calls == [G.INDEX, "https://dekalbcountyga.gov/sites/default/files/2026-11/q2.pdf"]
    assert G.run("2026-12-01T14:00:00Z", st, out, get=lambda u: Resp(status=403), epd=[], places=PLACES) == 1
    assert json.loads(out.read_text())["count"] == 12             # the records are kept
    st.unlink()
    G.run("2026-12-02T14:00:00Z", st, out, get=lambda u: Resp(text=INDEX) if u == G.INDEX else Resp(status=503),
          epd=[], places=PLACES)
    assert json.loads(out.read_text())["count"] == 12             # a lost state never drops a record


def test_status_intervals_from_reported_to_restored():
    from build import status as S
    rules = S.load_rules()
    r = recs(q2026Q3="q3_2026")["spill:2026:91"]
    ivs = S._event_intervals(r, "GA", datetime(2026, 7, 19, 12, tzinfo=UTC), None, rules)
    assert ivs[0]["rule"] == "discharge"
    assert S.parse_time(ivs[0]["start"]) == datetime(2026, 7, 18, 14, 17, tzinfo=UTC)
    assert S.parse_time(ivs[0]["end"]) == datetime(2026, 7, 18, 17, 30, tzinfo=UTC)
    assert any(iv["rule"] == "caution" for iv in ivs)
    # a spill whose restoration does not read: day-only when its time does not read; with the source in
    # unresolved.day_start_caution (W/shared-files.patch) it gets the 72-hour caution from the start of that day
    rules = json.loads(json.dumps(rules))
    rules["unresolved"]["day_start_caution"]["sources"].append(G.SOURCE_ID)
    st = state_of(q2026Q2="q2_2026_tbd")
    st["reports"]["2026Q2"]["rows"][0]["time"] = "TBD"
    s = G.build(st, epd=[], places=PLACES)[0][0]
    assert s["time_precision"] == "day" and s["started_at"] == "2026-06-25"
    ivs = S._event_intervals(s, "GA", datetime(2026, 6, 26, 12, tzinfo=UTC), None, rules)
    assert ivs[0]["rule"] == "day_start_caution"
    assert S.parse_time(ivs[0]["end"]) == datetime(2026, 6, 28, 4, tzinfo=UTC)
