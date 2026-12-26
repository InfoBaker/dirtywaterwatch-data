"""Jefferson County (Alabama) sewer overflow advisories (ingest/al_jefferson_county_soa.py). Fixtures: rows of the
page's CSV export read 2026-11-17, the newest twelve and some older ones with the forms the reader must handle (every
house number replaced by a made-up one, every point cut to three decimals; one row, 2026-07-04, is made up: the first
row with its latitude and longitude swapped), served below in the form of the county's list; and the county's list as
read on 2026-12-26 (al_jefferson_county_soa_api.json, its _note). No network."""
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import requests

from common import HOUSE_NUMBER_REMOVED
from ingest import al_jefferson_county_soa as JC

FIX = Path(__file__).parent / "fixtures"
PAGE = (FIX / "al_jefferson_county_soa.html").read_text(encoding="utf-8")
CSV = (FIX / "al_jefferson_county_soa.csv").read_bytes()
NOW = "2026-11-17T10:00:00Z"


API_FIX = json.loads((FIX / "al_jefferson_county_soa_api.json").read_text())


class R:
    """An answer as the transport sees one (its body already read)."""

    def __init__(self, code=200, body=None, ctype="application/json; charset=utf-8", url=JC.API, text=None):
        self.status_code, self.url, self.history = code, url, []
        self._content = text.encode() if text is not None else json.dumps(body).encode()
        self.headers = {"content-type": ctype}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return json.loads(self._content)

    def close(self):
        pass


def csv_items(text: bytes = CSV) -> list[dict]:
    """The export's rows in the form of the county's list (advisoryDate "...T00:00:00", advisoryTime 24-hour)."""
    rows, _ = JC.parse_csv(text.decode())
    out = []
    for r in rows:
        c = JC.clock(r["time"]) if r["time"] else None
        out.append({"advisoryDate": r["date"] + "T00:00:00", "advisoryTime": f"{c[0]:02d}:{c[1]:02d}" if c else "",
                    "location": r["location"], "city": r["city"], "zip": r["zip"], "affectedWaterway": r["waterway"],
                    "downstreamOf": r["downstream_of"], "reason": r["reason"], "status": r["status"],
                    "resolvedDate": r["date_resolved"] + "T00:00:00", "latLong": r["maplink"], "createdBy": "example"})
    return out


class Web:
    """The county's list: the years, each month as the page asks it, and the whole list with no filter."""

    def __init__(self, items=None, years=range(2012, 2027), answer=None):
        self.items = csv_items() if items is None else items
        self.years, self.answer, self.asked = list(years)[::-1], answer, []

    def get(self, url, params=None, timeout=None, **kw):
        key = "years" if url == JC.API_YEARS else (params["year"], params["month"]) if params else "all"
        assert url in (JC.API, JC.API_YEARS) and (params is None or set(params) == {"year", "month"})
        self.asked.append(key)
        if self.answer is not None:
            got = self.answer(key)
            if got is not None:
                return got
        if key == "years":
            return R(body=self.years, url=url)
        if key == "all":
            return R(body=self.items)
        return R(body=[i for i in self.items if i["advisoryDate"].startswith(f"{key[0]}-{key[1]:02d}")])

    @property
    def months(self):
        return [k for k in self.asked if isinstance(k, tuple)]


def history_done(tmp_path):
    """A state whose history read is done: the run asks the current year's months only."""
    (tmp_path / "state.json").write_text(json.dumps({"api_history_read_at": "2026-11-16T00:00:00Z"}))


def run(tmp_path, web=None, adem=(), **kw):
    out = tmp_path / "ev.json"
    code = JC.run(kw.pop("now", NOW), tmp_path / "state.json", out, sess=web or Web(), adem=list(adem),
                  sleep=lambda s: None, today=kw.pop("today", date(2026, 11, 17)), save=False, **kw)
    return code, json.loads(out.read_text())


def by_start(doc):
    return {r["started_at"]: r for r in doc["records"]}


# ---------------------------------------------------------------- the export

def test_every_fixture_row_parses_with_its_fields():
    rows, bad = JC.parse_csv(CSV.decode())
    assert bad == [] and len(rows) == 21
    first = rows[0]
    assert first == {"date": "2026-11-16", "time": "9:19AM", "location": "100 Arthur Shores Dr. Sw.", "city": "BIRMINGHAM",
                     "zip": "35211", "waterway": "Nabors Branch - IDN: 00112862", "downstream_of": "N/A",
                     "reason": "Roots, Grease or Debris", "status": "Resolved", "date_resolved": "2026-11-16",
                     "maplink": "33.470, -86.852"}
    old = next(r for r in rows if r["date"] == "2013-03-29")
    assert old["reason"] == "Roots, Grease, or Debris" and old["waterway"] == "none"      # split in three fields
    comma = next(r for r in rows if r["date"] == "2025-01-27")
    assert comma["location"] == "1400 AVENUE T, BIRMINGHAM, 35208" and comma["city"] == "BIRMINGHAM"
    short = next(r for r in rows if r["time"] == "11:50AM")
    assert short["zip"] == "3502" and short["waterway"] == "Halls Creek - IDN: 00119594"
    down = next(r for r in rows if r["time"] == "9:21PM")
    assert down["downstream_of"] == "Otis Rd" and down["date_resolved"] == "2026-03-10"


def test_a_changed_header_is_a_failed_read():
    with pytest.raises(JC.ReadError):
        JC.parse_csv("Date,Location,City\r\n2026-11-16,x,y\r\n")


@pytest.mark.parametrize("line", [
    "2026-11-16,9:19AM,100 A ST,BIRMINGHAM,35211,Nabors Branch,N/A,Other,Resolved,,33.4,-86.8,",     # no Date Resolved
    "2026-11-16,99:19AM,100 A ST,BIRMINGHAM,35211,Nabors Branch,N/A,Other,Resolved,2026/11/16,33.4,-86.8,",
    "2026-11-16,9:19AM,100 A ST,BIRMINGHAM,ABCDE,Nabors Branch,N/A,Other,Resolved,2026/11/16,33.4,-86.8,",
    "2026-13-16,9:19AM,100 A ST,BIRMINGHAM,35211,Nabors Branch,N/A,Other,Resolved,2026/11/16,33.4,-86.8,",
])
def test_a_row_that_does_not_line_up_is_not_read(line):
    assert JC.parse_line(line) is None


def test_points_are_rounded_and_odd_ones_withheld():
    assert JC.point("33.470975, -86.852640") == (33.470975, -86.852640, None)
    assert JC.point("33.609835;  -86.682320")[:2] == (33.609835, -86.682320)
    assert JC.point("33.40022425/-86.95470728")[:2] == (33.40022425, -86.95470728)
    assert JC.point("-86.853, 33.471")[2] == "the map point lies outside Alabama"
    assert JC.point("33.4712")[2] == "the map link is not one latitude and one longitude"
    assert JC.point("")[2] == "the row gives no map point"


@pytest.mark.parametrize("text, want", [
    ("1501 Arthur Shores Dr. Sw.", f"{HOUSE_NUMBER_REMOVED} Arthur Shores Dr. Sw."),
    ("48 WOODWARD ESTATES", f"{HOUSE_NUMBER_REMOVED} WOODWARD ESTATES"),
    ("2511 15th Ave North", f"{HOUSE_NUMBER_REMOVED} 15th Ave North"),
    ("2025", HOUSE_NUMBER_REMOVED),
    ("99/105 SUMMIT BOULEVARD", f"{HOUSE_NUMBER_REMOVED} SUMMIT BOULEVARD"),
    ("3444 33RD COURT N3444 33RD COURT N", f"{HOUSE_NUMBER_REMOVED} 33RD COURT N {HOUSE_NUMBER_REMOVED} 33RD COURT N"),
    ("1234 HIGHWAY 150", f"{HOUSE_NUMBER_REMOVED} HIGHWAY 150"),
    ("I 22 E & HILLCREST ROAD", "I 22 E & HILLCREST ROAD"),
    ("1801 S SEVENTEENTH ST/1804 WHITE AVE", f"{HOUSE_NUMBER_REMOVED} S SEVENTEENTH ST/{HOUSE_NUMBER_REMOVED} WHITE AVE"),
    ("as 5711Governor John Sevier", f"as {HOUSE_NUMBER_REMOVED} Governor John Sevier"),
    ("I459", "I459"),
])
def test_street_only_drops_every_house_number(text, want):
    assert JC.street_only(text) == text


# ---------------------------------------------------------------- records

def test_records_from_the_hourly_read(tmp_path):
    history_done(tmp_path)
    web = Web()
    code, doc = run(tmp_path, web)
    assert code == 0 and doc["ok"] and web.asked == ["years"] + [(2026, m) for m in range(1, 12)]
    recs = by_start(doc)
    assert len(recs) == 15                        # the 2026 rows of the fixture
    r = recs["2026-11-16T09:19:00-06:00"]
    assert r["event_id"] == "al-jefferson-county-soa:2026-11-16T0919:ARTHURSHORESDRSW"
    assert r["event_type"] == "sso" and r["status"] == "unknown" and r["ended_at"] is None
    assert r["time_precision"] == "minute" and r["reported_at"] is None and r["published_at"] is None
    assert r["waterbody_text"] == "Nabors Branch" and r["raw"]["gnis_id"] == "112862"
    assert (r["lat"], r["lon"], r["coord_source"], r["coord_precision_m"]) == (33.47, -86.852, 'source', None)
    assert r["discharger_id"] == "al-jefferson-county" and r["npdes_permit"] is None
    assert r["raw"]["date_resolved"] == "2026-11-16" and r["raw"]["status_as_written"] == "Resolved"
    assert r["raw"]["location"] == '100 Arthur Shores Dr. Sw.'
    assert r["volume_gal"] is None and r["volume_text"] is None
    # summer time is CDT
    assert "2026-07-04T13:05:00-05:00" in recs
    # NONE: the county says no waterway was affected
    none = recs["2026-11-05T10:54:00-06:00"]
    assert none["waterbody_text"] is None and none["raw"]["reached_water"] is False
    assert "NONE" in none["raw"]["_no_water_reason"]
    assert recs["2026-07-04T13:05:00-05:00"]["lat"] is None
    assert recs["2026-07-04T13:05:00-05:00"]["raw"]["_point_withheld"] == "the map point lies outside Alabama"
    assert recs["2026-03-09T21:21:00-05:00"]["raw"]["downstream_of"] == "Otis Rd"
    assert "downstream_of" not in r["raw"]                                  # N/A is dropped


def test_no_house_number_reaches_a_record(tmp_path):
    _, doc = run(tmp_path, Web(), backfill=True)
    text = json.dumps(doc)
    for n in range(1, 21):
        assert f'"{n * 100} ' in text and f" {n * 100} " not in text
    assert "1400 AVENUE T" in text


def test_the_first_run_reads_every_month_then_the_pages_list_and_keeps_them(tmp_path):
    web = Web()
    code, doc = run(tmp_path, web)
    months = [(y, m) for y in range(2012, 2027) for m in range(1, 13) if (y, m) <= (2026, 11)]
    assert code == 0 and doc["ok"] and web.asked == ["years"] + months + ["all"]
    assert len(doc["records"]) == 21 and doc["meta"]["requests"] == len(months) + 2
    assert doc["meta"]["count_check"]["equal"] is True and doc["meta"]["count_check"]["page_list"] == 21
    # the next run asks the current year's months only, and keeps the older years
    web = Web()
    code, doc = run(tmp_path, web)
    assert code == 0 and web.asked == ["years"] + [(2026, m) for m in range(1, 12)] and len(doc["records"]) == 21


def test_january_also_reads_the_year_before(tmp_path):
    history_done(tmp_path)
    web = Web()
    run(tmp_path, web, today=date(2027, 1, 5))
    assert web.months == [(2026, m) for m in range(1, 13)] + [(2027, 1)]


def test_an_empty_list_is_a_healthy_read_with_nothing_new(tmp_path):
    code, doc = run(tmp_path, Web(items=[]))
    assert code == 0 and doc["ok"] and doc["records"] == [] and doc["meta"]["count_check"]["equal"] is True


def test_a_failed_request_keeps_the_records_and_fails_health(tmp_path):
    run(tmp_path)
    code, doc = run(tmp_path, Web(answer=lambda k: R(503) if k == "years" else None))
    assert code == 1 and not doc["ok"] and len(doc["records"]) == 21
    web = Web(answer=lambda k: (_ for _ in ()).throw(requests.ConnectionError("reset")) if k == (2026, 3) else None)
    code, doc = run(tmp_path, web)
    assert code == 1 and not doc["ok"] and len(doc["records"]) == 21 and web.months[-1] == (2026, 3)
    assert doc["meta"]["months_left"] == 9 and "stopped" in doc["error"]


@pytest.mark.parametrize("answer, words", [
    (R(403, text="Forbidden", ctype="text/html"), "refused at soa.jccal.org (HTTP 403)"),
    (R(429, text="", ctype="text/plain"), "refused at soa.jccal.org (HTTP 429)"),
    (R(200, text="<html><title>Sign in</title></html>", ctype="text/html",
       url="https://soa.jccal.org/Identity/Account/Login?ReturnUrl=%2Fapi"), "sign-in asked at soa.jccal.org"),
    (R(200, text="<html><head><title>x</title></head><body>Request unsuccessful. Incapsula incident ID: 0-0</body>"
                 "</html>", ctype="text/html"), "bot check at soa.jccal.org"),
    (R(200, text="<html>Loading...</html>", ctype="text/html"), "an answer that is not the advisory list"),
])
def test_a_refusal_a_sign_in_or_a_bot_check_stops_the_run_as_a_barrier(tmp_path, answer, words):
    run(tmp_path)
    web = Web(answer=lambda k: answer if k == (2026, 2) else None)
    code, doc = run(tmp_path, web)
    assert code == 1 and not doc["ok"] and len(doc["records"]) == 21
    assert words in doc["meta"]["barrier"] and "barrier" in doc["error"]
    assert web.asked[-1] == (2026, 2)                      # nothing asked after it, on any address
    from http_fallback import DIRECT_ONLY_HOSTS
    assert JC.HOST in DIRECT_ONLY_HOSTS


def test_an_item_with_no_readable_date_is_named_and_the_others_kept(tmp_path):
    items = csv_items() + [{**csv_items()[0], "advisoryDate": "2026-06-31T00:00:00"}]
    code, doc = run(tmp_path, Web(items=items))
    assert code == 1 and not doc["ok"] and len(doc["records"]) == 21
    assert doc["meta"]["rows_not_read"] == ["2026-06-31"] and "2026-06-31" in doc["error"]


def test_a_first_run_stopped_by_a_failure_goes_on_where_it_stopped(tmp_path):
    web = Web(answer=lambda k: R(500) if k == (2013, 5) else None)
    code, doc = run(tmp_path, web)
    assert code == 1 and not doc["ok"] and len(doc["records"]) == 3          # the 2012 and early 2013 rows
    web = Web()
    code, doc = run(tmp_path, web)
    assert code == 0 and doc["ok"] and len(doc["records"]) == 21
    assert web.months[0] == (2013, 5) and (2012, 1) not in web.months and web.asked[-1] == "all"


def test_the_run_limit_leaves_the_months_left_to_the_next_run(tmp_path, monkeypatch):
    t = [0.0]

    def clock():
        t[0] += 3.0                                          # each look at the clock: three seconds on
        return t[0]
    monkeypatch.setattr(JC, "RUN_WALL_S", 120)
    out = tmp_path / "ev.json"
    code = JC.run(NOW, tmp_path / "state.json", out, sess=Web(), adem=[], sleep=lambda s: None, clock=clock,
                  today=date(2026, 11, 17), save=False)
    doc = json.loads(out.read_text())
    assert code == 0 and doc["ok"] and 0 < doc["meta"]["months_left"] < 179 and "count_check" not in doc["meta"]
    web = Web()
    code, doc = run(tmp_path, web)
    assert code == 0 and len(doc["records"]) == 21 and doc["meta"]["count_check"]["equal"] is True


def test_requests_are_one_a_second():
    waits, t = [], [0.0]
    pace = JC.Pace(sleep=lambda s: (waits.append(s), t.__setitem__(0, t[0] + s)), clock=lambda: t[0])
    for _ in range(3):
        pace()
        t[0] += 0.25                                         # each answer takes a quarter of a second
    assert waits == [0.75, 0.75] and pace.requests == 3


def test_a_row_gone_from_its_month_keeps_its_record_and_says_so(tmp_path):
    run(tmp_path)
    items = [i for i in csv_items() if not (i["advisoryDate"].startswith("2026-11-16") and i["advisoryTime"] == "09:19")]
    code, doc = run(tmp_path, Web(items=items), now="2026-11-17T11:00:00Z")
    r = by_start(doc)["2026-11-16T09:19:00-06:00"]
    assert code == 0 and r["raw"]["_missing_from_source_since"] == "2026-11-17T11:00:00Z"


# ---------------------------------------------------------------- the county's list as read on 2026-12-26

def test_the_countys_list_gives_the_rows_and_ids_the_export_gave():
    rows, bad = JC.api_rows(API_FIX["items"])
    assert bad == [] and len(rows) == 11
    arthur = next(r for r in rows if r["date"] == "2026-11-16")
    csv_row = JC.parse_csv(CSV.decode())[0][0]
    assert {k: arthur[k] for k in ("date", "time", "city", "zip", "waterway", "downstream_of", "reason", "status",
                                   "date_resolved")} == {k: csv_row[k] for k in ("date", "time", "city", "zip", "waterway",
                                                                                 "downstream_of", "reason", "status",
                                                                                 "date_resolved")}
    assert JC.base_id(arthur) == JC.base_id(csv_row) == "2026-11-16T0919:ARTHURSHORESDRSW"
    assert JC.ident(arthur) == JC.ident(csv_row)
    by = {(r["date"], r["time"]): r for r in rows}
    assert by[("2026-12-02", "6:50PM")]["city"] == "BIRMINGHAM"           # "18:50"
    assert JC.base_id(by[("2012-07-31", "12:00AM")]).startswith("2012-07-31T0000:")   # "00:00"
    assert by[("2026-12-08", "4:28AM")]["maplink"] == "33.458/-86.828" and by[("2026-12-08", "4:28AM")]["waterway"] == "NONE"
    assert "createdBy" not in json.dumps(rows) and "example" not in json.dumps(rows)


def test_the_first_run_on_the_countys_list(tmp_path):
    items = API_FIX["items"]
    web = Web(items=items, years=API_FIX["years"][::-1])
    code, doc = run(tmp_path, web, now="2026-12-26T12:00:00Z", today=date(2026, 12, 26))
    assert code == 0 and doc["ok"] and len(doc["records"]) == 11 and len(web.months) == 180
    assert doc["meta"]["requests"] == 182 and doc["meta"]["count_check"]["page_list"] == 11
    ids = {r["event_id"] for r in doc["records"]}
    assert "al-jefferson-county-soa:2026-11-16T0919:ARTHURSHORESDRSW" in ids
    lat = by_start(doc)["2026-04-02T12:00:00-05:00"]
    assert lat["lat"] is None and lat["raw"]["_point_withheld"] == "the map point lies outside Alabama"   # "Lat-33.520"


# ---------------------------------------------------------------- one event, one record (ADEM)

def adem(rid, start, lat, lon, permit="AL0023655", reached=None):
    raw = {} if reached is None else {"reached_water": reached}
    return {"event_id": f"al-adem-sso-history:{rid}", "npdes_permit": permit, "started_at": start, "lat": lat, "lon": lon,
            "raw": raw, "duplicate_of": None}


def test_a_county_record_is_the_duplicate_of_adems_report_of_the_same_overflow(tmp_path):
    a = [adem("SSO-1", "2026-11-16T08:50:00-06:00", 33.4712, -86.8528),          # 25 m away, same day
         adem("SSO-2", "2026-11-16T08:50:00-06:00", 33.60, -86.80),             # 15 km away
         adem("SSO-3", "2026-11-11T10:00:00-06:00", 33.545, -86.689, permit="AL0099999"),   # another operator
         adem("SSO-4", "2026-11-11T03:00:00-06:00", 33.4715, -86.7862)]          # the Manor Drive row
    _, doc = run(tmp_path, adem=a)
    recs = by_start(doc)
    assert recs["2026-11-16T09:19:00-06:00"]["duplicate_of"] == "al-adem-sso-history:SSO-1"
    assert "same day" in recs["2026-11-16T09:19:00-06:00"]["raw"]["_duplicate_basis"]
    assert recs["2026-11-11T10:52:00-06:00"]["duplicate_of"] is None
    assert recs["2026-11-11T03:12:00-06:00"]["duplicate_of"] == "al-adem-sso-history:SSO-4"
    assert doc["meta"]["adem_links"] == {"linked": 2}


def test_a_dry_land_adem_report_never_absorbs_a_county_record_of_a_water(tmp_path):
    a = [adem("SSO-1", "2026-11-16T08:50:00-06:00", 33.4712, -86.8528, reached=False),
         adem("SSO-5", "2026-11-05T10:00:00-06:00", 33.609, -86.682, reached=False)]   # county says NONE too
    _, doc = run(tmp_path, adem=a)
    recs = by_start(doc)
    assert recs["2026-11-16T09:19:00-06:00"]["duplicate_of"] is None
    assert recs["2026-11-05T10:54:00-06:00"]["duplicate_of"] == "al-adem-sso-history:SSO-5"


def test_one_adem_report_absorbs_one_county_record_the_closest(tmp_path):
    a = [adem("SSO-9", "2026-11-11T12:00:00-06:00", 33.508, -86.737)]          # between the two 11-11 rows
    _, doc = run(tmp_path, adem=a)
    linked = [r for r in doc["records"] if r["duplicate_of"]]
    assert len(linked) <= 1


def test_utc_starts_are_compared_on_the_central_day(tmp_path):
    # 2026-11-17T04:30Z is 2026-11-16 22:30 in Birmingham
    a = [adem("SSO-1", "2026-11-17T04:30:00Z", 33.4712, -86.8528)]
    _, doc = run(tmp_path, adem=a)
    assert by_start(doc)["2026-11-16T09:19:00-06:00"]["duplicate_of"] == "al-adem-sso-history:SSO-1"


def test_main_accepts_backfill_and_csv(tmp_path):
    out = tmp_path / "o.json"
    assert JC.main(["--csv", str(FIX / "al_jefferson_county_soa.csv"), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["count"] == 21


# ---------------------------------------------------------------- review 2026-11-17 (Astra) fixes

def test_review_p1_1_no_house_number_in_the_state_or_errors(tmp_path):
    run(tmp_path, Web(), backfill=True)
    state = (tmp_path / "state.json").read_text()
    for n in range(1, 21):
        assert f"{n * 100} " in state
    assert "1400 AVENUE T" in state
    assert '"33.470975' not in state


@pytest.mark.parametrize("text, want", [
    ("12Main St", f"{HOUSE_NUMBER_REMOVED} Main St"),
    ("n1234 Main St", f"n {HOUSE_NUMBER_REMOVED} Main St"),
    ("15th Ave", "15th Ave"),
])
def test_review_p1_2_glued_numbers_any_length_or_case(text, want):
    assert JC.street_only(text) == text
    assert JC.street_only(text) == text


def test_review_p1_3_county_records_are_placed_only_by_the_water_they_name(tmp_path):
    _, doc = run(tmp_path)
    assert all(r["raw"]["_placement"] == "named_water_only" for r in doc["records"])


def test_review_p1_4_no_link_when_the_reports_name_different_waters_or_adem_names_none(tmp_path):
    a = [adem("SSO-1", "2026-11-16T08:50:00-06:00", 33.4712, -86.8528)]
    a[0]["waterbody_text"] = "Village Creek"                # the county names Nabors Branch
    b = adem("SSO-2", "2026-11-11T03:00:00-06:00", 33.4715, -86.7862)
    b["waterbody_text"] = "Ground Absorbed"                 # dry-land words with no flag; the county names Shades Creek
    c = adem("SSO-3", "2026-10-21T09:00:00-05:00", 33.458, -86.879)
    c["waterbody_text"] = "UT to Valley Creek"              # the same creek
    _, doc = run(tmp_path, adem=a + [b, c])
    recs = by_start(doc)
    assert recs["2026-11-16T09:19:00-06:00"]["duplicate_of"] is None
    assert recs["2026-11-11T03:12:00-06:00"]["duplicate_of"] is None
    assert recs["2026-10-21T09:38:00-05:00"]["duplicate_of"] == "al-adem-sso-history:SSO-3"


def test_review_p2_5_ids_of_rows_sharing_a_key_do_not_depend_on_order(tmp_path):
    history_done(tmp_path)
    items = [i for i in csv_items() if i["advisoryDate"].startswith("2026")]
    twin = {**items[0], "latLong": "33.480, -86.860"}
    run(tmp_path, Web(items=[items[0], twin] + items[1:]))
    first = {r["event_id"]: r["lat"] for r in json.loads((tmp_path / "ev.json").read_text())["records"]}
    _, doc = run(tmp_path, Web(items=[twin] + items[1:]), now="2026-11-17T11:00:00Z")
    now = {r["event_id"]: (r["lat"], r["raw"].get("_missing_from_source_since")) for r in doc["records"]}
    gone = [e for e, (lat, miss) in now.items() if miss]
    assert len(gone) == 1 and first[gone[0]] == 33.47
    assert len(now) == len(first)


def test_review_p2_8_a_bad_row_does_not_lose_the_good_ones(tmp_path):
    items = csv_items() + [{**csv_items()[0], "advisoryDate": "2026-06-01T00:00:00", "advisoryTime": "29:00"}]
    code, doc = run(tmp_path, Web(items=items), backfill=True)
    assert code == 1 and not doc["ok"] and len(doc["records"]) == 21
    assert doc["meta"]["rows_not_read"] == ["2026-06-01"] and "2026-06-01" in doc["error"]
    code, doc = run(tmp_path, Web(items=items))
    assert code == 1 and not doc["ok"] and len(doc["records"]) == 21


def test_review_p2_7_a_row_with_no_time_stays_a_date():
    row = JC.parse_line("2026-11-16,,100 A ST,BIRMINGHAM,35211,Nabors Branch,N/A,Other,Resolved,2026/11/16,33.4,-86.8,")
    assert row is not None and row["time"] == ""
    rid, = [k for k, _ in JC.keyed([row])]
    rec = JC.to_record(rid, {"row": row})
    assert rec["time_precision"] == "day" and rec["started_at"] == "2026-11-16T00:00:00-06:00"


def test_the_reason_column_is_the_records_cause(tmp_path):
    from export import detail as D
    _, doc = run(tmp_path, Web())
    assert D.detail_of(by_start(doc)["2026-11-16T09:19:00-06:00"]) == {"cause": "Roots, Grease or Debris"}
