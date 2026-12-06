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
    # the combined reports of 2012 to 2015 are the parts of the County's November 2016 supplement (2013S)
    assert set(links) == {"2026Q3", "2019Q3", "2016Q1", "2013S"}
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
    two = [dict(epd[0], event_id="e1", started_at="2026-07-18", outfall_name="100 North Decatur Road", waterbody_text=None),
           dict(epd[0], event_id="e2", started_at="2026-07-18", outfall_name="100 North Decatur Road", waterbody_text=None)]
    assert G.link_epd(out2, two)["not linked: several reports of one day and place"] >= 1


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


# ---------------------------------------------------------------- review findings (gpt-6-luna, 2026-11-29)

EPD_ROW = {"event_id": "ga-epd-spills:a", "npdes_permit": "GA0024147", "discharger_id": "ga-dekalb-dwm",
           "started_at": "2026-07-05", "outfall_name": "100 SOUTH COLUMBIA DR", "waterbody_text": "Shoal Creek"}


def _linked(epd, edit=None):
    out, _ = G.build(state_of(q2026Q3="q3_2026"), epd=[], places=PLACES)
    by = {r["source_record_id"]: r for r in out}
    if edit:
        edit(by)
    counts = G.link_epd(out, epd)
    return counts, by["spill:2026:86"]


def test_link_epd_needs_the_same_house_number_or_manhole():
    """Finding 2: a spill at another house number on the same street and day is another spill: never linked (a
    record shown twice is better than a real record hidden). One side with no house number: in doubt, no link. The
    same manhole id on both sides links; no number on either side links only one-to-one with the same water."""
    counts, s86 = _linked([dict(EPD_ROW, outfall_name="900 SOUTH COLUMBIA DR")])
    assert s86["duplicate_of"] is None and "linked" not in counts
    counts, s86 = _linked([dict(EPD_ROW, outfall_name="SOUTH COLUMBIA DR")])
    assert s86["duplicate_of"] is None and "linked" not in counts
    counts, s86 = _linked([dict(EPD_ROW, outfall_name="SOUTH COLUMBIA DR AT MANHOLE 234-S145")])
    assert s86["duplicate_of"] == "ga-epd-spills:a" and counts["linked"] == 1

    def unnumbered(by):
        by["spill:2026:86"]["raw"]["address"] = "South Columbia Drive"
    counts, s86 = _linked([dict(EPD_ROW, outfall_name="SOUTH COLUMBIA DR")], unnumbered)
    assert s86["duplicate_of"] == "ga-epd-spills:a"
    counts, s86 = _linked([dict(EPD_ROW, outfall_name="SOUTH COLUMBIA DR", waterbody_text=None)], unnumbered)
    assert s86["duplicate_of"] is None


def _one_row(**fields):
    st = state_of(q2026Q3="q3_2026")
    row = next(x for x in st["reports"]["2026Q3"]["rows"] if x["no"] == "85")
    row.update(date_revised=None, time_revised=None, **fields)
    return {r["source_record_id"]: r for r in G.build(st, epd=[], places=PLACES)[0]}["spill:2026:85"]


def test_a_restoration_before_a_start_in_the_clock_change_gives_no_end():
    """Finding 4: a time reported in the hour the spring change skips is dated to the day; a restoration before the
    earliest instant that time can be (the change itself) gives no end."""
    s = _one_row(date="3/8/2026", time="2:30", restoration_date="3/8/2026", restoration_time="1:30")
    assert s["time_precision"] == "day" and s["ended_at"] is None and s["status"] == "unknown"
    assert "end_note" in s["raw"]
    s = _one_row(date="3/8/2026", time="2:30", restoration_date="3/8/2026", restoration_time="3:15")
    assert s["ended_at"] == "2026-03-08T03:15:00-04:00" and s["status"] == "ended"
    # the autumn change repeats 1:30: a restoration before its first reading gives no end
    s = _one_row(date="11/1/2026", time="1:30", restoration_date="11/1/2026", restoration_time="0:45")
    assert s["time_precision"] == "day" and s["ended_at"] is None
    s = _one_row(date="11/1/2026", time="1:30", restoration_date="11/1/2026", restoration_time="2:10")
    assert s["ended_at"] == "2026-11-01T02:10:00-05:00"


def test_an_impossible_date_is_a_row_not_read():
    """Finding 8 (the same check here): a row whose date reported is no date is counted not read."""
    pages = [p.replace("7/1/2026 10:30", "2/30/2026 10:30", 1) for p in P["q3_2026"]]
    rep = G.parse_report(pages)
    assert len(rep["rows"]) == 11 and rep["not_read"] == {"spill": 1}


def test_a_read_with_pages_not_read_never_shrinks_the_saved_rows(monkeypatch):
    """Finding 1 (the same rule here): a read where a page fails never replaces a saved read it lacks rows of."""
    import hashlib
    st = {"reports": {}}
    monkeypatch.setattr(G.C, "pdf_pages", lambda content: (P["q3_2026"], 0))
    G.read_report(st, "2026Q3", {"url": "u3"}, b"full", "2026-11-29T12:00:00Z")
    part = list(P["q3_2026"])
    part[3] = ""
    monkeypatch.setattr(G.C, "pdf_pages", lambda content: (part, 1))
    for version in (G.PARSER_VERSION, G.PARSER_VERSION - 1):
        st["reports"]["2026Q3"]["parser_version"] = version
        G.read_report(st, "2026Q3", {"url": "u3"}, b"partial", "2026-11-30T12:00:00Z")
        assert len(st["reports"]["2026Q3"]["rows"]) == 12
        assert st["reports"]["2026Q3"]["sha256"] == hashlib.sha256(b"full").hexdigest()
        assert "page" in st["pending"]["2026Q3"]["reason"]


def test_a_report_pending_past_its_retry_makes_the_run_partial(tmp_path, monkeypatch):
    """Finding 5: a listed report still failing when its daily retry comes makes the run partial (health false,
    exit 1, the records written, the report named); read at last, the run is whole again."""
    monkeypatch.setattr(G.C, "pdf_pages", lambda content: (P[content.decode()], 0))
    up = {"q2": True}

    def get(u):
        if u == G.INDEX:
            return Resp(text=INDEX)
        if u.endswith("q3.pdf"):
            return Resp(content=b"q3_2026")
        if u.endswith("q2.pdf") and up["q2"] is False:
            return Resp(content=b"q2_2026_tbd")
        return Resp(status=503)
    up["q2"] = None
    out, st = tmp_path / "ev.json", tmp_path / "st.json"
    assert G.run("2026-11-29T12:00:00Z", st, out, get=get, epd=[], places=PLACES) == 0
    assert json.loads(out.read_text())["ok"] is True
    assert G.run("2026-11-30T13:00:00Z", st, out, get=get, epd=[], places=PLACES) == 1
    doc = json.loads(out.read_text())
    assert doc["ok"] is False and "2026Q2" in doc["error"] and doc["count"] == 12
    up["q2"] = False
    assert G.run("2026-12-01T14:00:00Z", st, out, get=get, epd=[], places=PLACES) == 0
    doc = json.loads(out.read_text())
    assert doc["ok"] is True and doc["meta"]["pending"] == {}


def test_a_new_address_read_less_completely_is_not_fetched_again_every_hour(monkeypatch):
    """A quarter's new address whose read lacks rows is kept out (the earlier read stands) and not fetched again
    each hour: its attempt is recorded."""
    st = {"reports": {}}
    monkeypatch.setattr(G.C, "pdf_pages", lambda content: (P["q3_2026"], 0))
    G.read_report(st, "2026Q3", {"url": "u3"}, b"full", "2026-11-29T12:00:00Z")
    part = list(P["q3_2026"])
    part[3] = ""
    monkeypatch.setattr(G.C, "pdf_pages", lambda content: (part, 0))
    G.read_report(st, "2026Q3", {"url": "u3-new"}, b"less", "2026-11-29T13:00:00Z")
    assert st["reports"]["2026Q3"]["url"] == "u3" and "2026Q3" not in st.get("pending", {})
    links = {"2026Q3": {"url": "u3-new", "title": "DeKalb County 2026 3rd Quarterly Report"}}
    assert G.due(st, links, "2026-11-29T14:00:00Z", False) == []


def test_link_epd_on_real_epd_rows():
    """Georgia EPD's OVERFLOW_LOCATION ends with the city, state and ZIP ("... Decatur, Georgia 30030"): compared
    after that tail is removed. Fixture ga_epd_dekalb_rows.json: the real EPD rows (ga-epd-spills snapshot of
    2026-11-28) of the days and streets of this fixture's Q3 2026 spills, trimmed, house numbers replaced as in the
    County fixture. The County record is the duplicate of EPD's row (the statewide list)."""
    epd = json.loads((FIX / "ga_epd_dekalb_rows.json").read_text())["records"]
    out, _ = G.build(state_of(q2026Q3="q3_2026"), epd=[], places=PLACES)
    counts = G.link_epd(out, epd)
    by = {r["source_record_id"]: r.get("duplicate_of") for r in out}
    day = lambda n: (by[f"spill:2026:{n}"] or "").split("-")[3]
    assert {n for n in range(85, 93) if by[f"spill:2026:{n}"]} == {85, 88, 89, 90, 91, 92}
    assert [day(n) for n in (85, 88, 89, 90, 91, 92)] == ["20260701", "20260709", "20260708", "20260713", "20260718",
                                                        "20260718"]
    assert by["spill:2026:92"].endswith("n-decatur-rd-decatur-ga-30033")
    # spill 86: EPD lists three rows of that place on its two days (never linked); 87: EPD writes "Shoals Creek"
    assert by["spill:2026:86"] is None and by["spill:2026:87"] is None
    assert counts["linked"] == 6
    # the "City, GA ZIP" form, and another house number on the same street and day
    out, _ = G.build(state_of(q2026Q3="q3_2026"), epd=[], places=PLACES)
    row = next(e for e in epd if "shallowford" in e["event_id"])
    G.link_epd(out, [dict(row, outfall_name="100 Shallowford Road, Chamblee, GA 30341")])
    assert {r["source_record_id"]: r.get("duplicate_of") for r in out}["spill:2026:85"] == row["event_id"]
    out, _ = G.build(state_of(q2026Q3="q3_2026"), epd=[], places=PLACES)
    G.link_epd(out, [dict(row, outfall_name="200 Shallowford Road Chamblee, Georgia 30341")])
    assert {r["source_record_id"]: r.get("duplicate_of") for r in out}["spill:2026:85"] is None
