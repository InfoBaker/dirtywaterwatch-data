"""The rain record at the turn of a year (build/rain_thresholds.py iem_daily, read by build/rain_history.py and
build/rain_sso.py), as measured on 2027-01-01: the year just ended had been read only to each point's last request
(Dec. 22 to 30), so from Jan. 2, 00:00 Chicago time, a past year is asked through Dec. 31 until its answer is final,
then never; until the new year has a complete day on the record's calendar (America/Chicago) nothing is asked for it
and it counts as held; an answer with no value dated in its own year (Jan. 1 left one row dated Dec. 31 of the year
before, or no row) is never read as that year's record and is asked again at the next pass whatever its age; a row
dated outside its file's year is never read; a refusal counts as a failed request. Every test pins the clock."""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from build import rain_history as R  # noqa: E402
from build import rain_sso as SS  # noqa: E402
from build import rain_thresholds as RT  # noqa: E402

JAN1 = datetime(2027, 1, 1, 15, 6, tzinfo=UTC)
JAN2 = datetime(2027, 1, 2, 15, 6, tzinfo=UTC)
CUTOFF_2026 = datetime(2027, 1, 2, 6, 0, tzinfo=UTC)          # Jan. 2, 00:00 Chicago time
URL_DAYS = re.compile(r"/multiday/(\d{4}-\d{2}-\d{2})/(\d{4}-\d{2}-\d{2})/")


def rain(d: date) -> float:
    """The synthetic radar: 0.6 inch every 7th day from 2024-01-01, dry otherwise."""
    return 0.6 if (d - date(2024, 1, 1)).days % 7 == 0 else 0.0


def days(d1: date, d2: date):
    d = d1
    while d <= d2:
        yield d
        d += timedelta(days=1)


class Resp:
    def __init__(self, code, text):
        self.status_code, self.text = code, text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class Service:
    """The point service: answers each day of the asked range with the synthetic radar (status codes given in turn,
    200 once they run out; rows cut after `cut`); an inverted range is answered as the service did on 2027-01-01
    (one row dated d2, no value). Records every address asked."""

    def __init__(self, codes=(), missing=(), cut=None):
        self.codes, self.urls, self.missing, self.cut = list(codes), [], set(missing), cut

    def get(self, url, **kw):
        self.urls.append(url)
        code = self.codes.pop(0) if self.codes else 200
        d1, d2 = (date.fromisoformat(x) for x in URL_DAYS.search(url).groups())
        if d2 < d1:
            rows = [{"date": d2.isoformat(), "mrms_precip_in": None, "prism_precip_in": None}]
        else:
            rows = [{"date": d.isoformat(), "mrms_precip_in": None if d in self.missing else rain(d),
                     "prism_precip_in": 0.0} for d in days(d1, min(d2, self.cut or d2))]
        return Resp(code, json.dumps({"data": rows}))

    def ranges(self):
        return [tuple(date.fromisoformat(x) for x in URL_DAYS.search(u).groups()) for u in self.urls]


@pytest.fixture
def iem(tmp_path, monkeypatch):
    """The cache in a scratch folder, no pause, the clock on 2027-01-01 15:06Z (change Clock.at to move it)."""
    d = tmp_path / "iem"
    d.mkdir()
    monkeypatch.setattr(RT, "IEM_DIR", d)
    monkeypatch.setattr(RT, "IEM_PAUSE_S", 0)

    class Clock:
        at = JAN1
    monkeypatch.setattr(RT, "utc_now", lambda: Clock.at)
    return d, Clock


def cached(d: Path, lat, lon, y, rows, asked_to=None, fetched="2026-12-25T15:00:00Z", mtime=None):
    """A cached answer as the reader writes it; rows: [(date, value)]."""
    src = RT.IEM_URL.format(d1=date(y, 1, 1), d2=asked_to or date(y, 12, 31), lat=lat, lon=lon)
    p = d / f"{lat:.2f}_{lon:.2f}_{y}.json"
    p.write_text(json.dumps({"source": src, "fetched_at": fetched,
                             "data": [{"date": x.isoformat(), "mrms_precip_in": v, "prism_precip_in": None}
                                      for x, v in rows]}, separators=(",", ":")))
    if mtime is not None:
        os.utime(p, (mtime.timestamp(), mtime.timestamp()))
    return p


def full_year(y, last=None):
    return [(x, rain(x)) for x in days(date(y, 1, 1), last or date(y, 12, 31))]


def leftover(d: Path, lat, lon, y=2027, form="row", at=JAN1):
    """What Jan. 1 left in the cache: the answer to Jan. 1 to Dec. 31 of the year before (one row dated Dec. 31, no
    value), or the no-row form; written an hour before `at`."""
    rows = [(date(y - 1, 12, 31), None)] if form == "row" else []
    return cached(d, lat, lon, y, rows, asked_to=date(y - 1, 12, 31), fetched=(at - timedelta(hours=1)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"), mtime=at - timedelta(hours=1))


# ---------------------------------------------------------------- rule 1: a past year is read to its end, once

# ---------------------------------------------------------------- a complete day is a day of the record's calendar

@pytest.mark.parametrize("at, ends", [
    (datetime(2027, 1, 1, 5, 59, tzinfo=UTC), None),                 # Chicago still Dec. 31
    (datetime(2027, 1, 1, 6, 1, tzinfo=UTC), None),                  # Chicago Jan. 1: no day of 2027 ended
    (datetime(2027, 1, 2, 5, 59, tzinfo=UTC), None),                 # 03:00Z or 05:59Z on Jan. 2: still Jan. 1 there
    (datetime(2027, 1, 2, 6, 1, tzinfo=UTC), date(2027, 1, 1)),      # Jan. 1 has ended in Chicago
    (datetime(2027, 7, 15, 4, 59, tzinfo=UTC), date(2027, 7, 13)),   # daylight time: the boundary is 05:00Z
    (datetime(2027, 7, 15, 5, 1, tzinfo=UTC), date(2027, 7, 14)),
])
def test_the_last_complete_day_is_read_on_chicago_time(iem, at, ends):
    d, clock = iem
    clock.at = at
    span = RT.iem_range(2027, RT.record_today(at))
    assert (span[1] if span else None) == ends
    s = Service()
    RT.iem_daily(41.0, -80.0, [2027], session=s, budget=RT.RequestBudget(5))
    assert s.ranges() == ([(date(2027, 1, 1), ends)] if ends else [])
    assert RT.iem_held(41.0, -80.0, [2027]) == (ends is None or ends == date(2027, 1, 1) or ends.month == 7)


def test_at_03z_on_jan_2_the_new_year_is_held_and_nothing_is_asked(iem, tmp_path, monkeypatch):
    d, clock = iem
    clock.at = datetime(2027, 1, 2, 3, 0, tzinfo=UTC)
    cached(d, 41.0, -80.0, 2026, full_year(2026), fetched="2027-01-01T12:00:00Z")
    leftover(d, 41.0, -80.0, at=clock.at)
    s = Service()
    assert len(RT.iem_daily(41.0, -80.0, [2026, 2027], session=s, budget=RT.RequestBudget(5))) == 365
    assert s.urls == [] and RT.iem_held(41.0, -80.0, [2026, 2027])


# ---------------------------------------------------------------- a past year: asked from the cutoff until final

def test_before_the_cutoff_an_existing_past_year_file_is_not_asked(iem):
    d, clock = iem
    cached(d, 41.0, -80.0, 2026, full_year(2026, date(2026, 12, 24)), asked_to=date(2026, 12, 24))
    for at in (JAN1, CUTOFF_2026 - timedelta(minutes=1)):
        clock.at = at
        s = Service()
        out = RT.iem_daily(41.0, -80.0, [2026], session=s, budget=RT.RequestBudget(5))
        assert s.urls == [] and max(out) == date(2026, 12, 24)        # it serves as it is
    s = Service()                                                      # a missing file is asked as before
    RT.iem_daily(42.0, -80.0, [2026], session=s, budget=RT.RequestBudget(5))
    assert s.ranges() == [(date(2026, 1, 1), date(2026, 12, 31))]
    assert not RT.iem_final(json.loads((d / "42.00_-80.00_2026.json").read_text()), 2026)   # before the cutoff


def test_a_past_year_that_ends_dec_24_is_asked_through_dec_31_from_the_cutoff_and_then_never(iem):
    d, clock = iem
    clock.at = CUTOFF_2026
    p = cached(d, 41.0, -80.0, 2026, full_year(2026, date(2026, 12, 24)), asked_to=date(2026, 12, 24))
    s, b = Service(), RT.RequestBudget(10)
    out = RT.iem_daily(41.0, -80.0, [2026], session=s, budget=b)
    assert s.ranges() == [(date(2026, 1, 1), date(2026, 12, 31))]
    assert max(out) == date(2026, 12, 31) and len(out) == 365
    assert b.used == 1 and dict(b.by_year) == {2026: 1} and b.completed == 1
    assert RT.iem_final(json.loads(p.read_text()), 2026)
    clock.at = JAN2
    s2 = Service()
    assert RT.iem_daily(41.0, -80.0, [2026], session=s2, budget=b) == out and s2.urls == [] and b.used == 1


def test_a_full_year_address_with_rows_cut_at_dec_24_is_not_final_and_is_asked_again(iem):
    d, clock = iem
    clock.at = JAN2
    p = cached(d, 41.0, -80.0, 2026, full_year(2026, date(2026, 12, 24)), fetched="2027-01-02T07:00:00Z")
    assert json.loads(p.read_text())["source"].endswith("/2026-01-01/2026-12-31/41.00/-80.00/json")
    assert not RT.iem_final(json.loads(p.read_text()), 2026)
    s = Service()
    RT.iem_daily(41.0, -80.0, [2026], session=s, budget=RT.RequestBudget(5))
    assert len(s.urls) == 1 and RT.iem_final(json.loads(p.read_text()), 2026)


def test_a_cut_short_answer_never_replaces_a_longer_file(iem):
    d, clock = iem
    clock.at = JAN2
    p = cached(d, 41.0, -80.0, 2026, full_year(2026, date(2026, 12, 30)), asked_to=date(2026, 12, 30))
    before = p.read_bytes()
    b = RT.RequestBudget(5)
    out = RT.iem_daily(41.0, -80.0, [2026], session=Service(cut=date(2026, 12, 24)), budget=b)
    assert p.read_bytes() == before and max(out) == date(2026, 12, 30) and b.completed == 0 and b.failures == 0
    s = Service()                                                      # not final: the next pass asks again
    RT.iem_daily(41.0, -80.0, [2026], session=s, budget=b)
    assert len(s.urls) == 1 and RT.iem_final(json.loads(p.read_text()), 2026)


def test_dec_31_with_the_services_empty_value_after_the_cutoff_is_final(iem):
    d, _ = iem
    no_value = [(x, v if x != date(2026, 12, 31) else None) for x, v in full_year(2026)]
    p = cached(d, 41.0, -80.0, 2026, no_value, fetched="2027-01-02T06:00:00Z")
    assert RT.iem_final(json.loads(p.read_text()), 2026)
    cached(d, 41.0, -80.0, 2026, [], fetched="2027-01-05T00:00:00Z")   # no row at all: never final
    assert not RT.iem_final(json.loads(p.read_text()), 2026)


def test_a_dec_31_value_fetched_before_the_cutoff_is_asked_once_more_after_it(iem):
    d, clock = iem
    p = cached(d, 41.0, -80.0, 2026, full_year(2026), fetched="2027-01-01T12:00:00Z")
    assert not RT.iem_final(json.loads(p.read_text()), 2026)           # a part-day value of Dec. 31 may be in it
    s = Service()
    RT.iem_daily(41.0, -80.0, [2026], session=s, budget=RT.RequestBudget(5))
    assert s.urls == []                                                # Jan. 1: before the cutoff
    clock.at = JAN2
    RT.iem_daily(41.0, -80.0, [2026], session=s, budget=RT.RequestBudget(5))
    assert s.ranges() == [(date(2026, 1, 1), date(2026, 12, 31))] and RT.iem_final(json.loads(p.read_text()), 2026)
    RT.iem_daily(41.0, -80.0, [2026], session=s, budget=RT.RequestBudget(5))
    assert len(s.urls) == 1


def test_a_final_past_year_costs_no_request(iem):
    d, clock = iem
    clock.at = JAN2
    for y in range(2015, 2026):
        cached(d, 41.0, -80.0, y, full_year(y))                       # fetched 2026-12-25: after each cutoff
    # the older form of the cache: the service's whole answer, no source or fetch time, a value for Dec. 31
    old_rows = [{"date": x.isoformat(), "mrms_precip_in": 0.0} for x in days(date(2014, 1, 1), date(2014, 12, 31))]
    (d / "41.00_-80.00_2014.json").write_text(json.dumps({"data": old_rows}))
    s, b = Service(), RT.RequestBudget(10)
    out = RT.iem_daily(41.0, -80.0, list(range(2014, 2026)), session=s, budget=b)
    assert s.urls == [] and b.used == 0 and len(out) == sum(366 if y % 4 == 0 else 365 for y in range(2014, 2026))
    (d / "41.00_-80.00_2014.json").write_text(json.dumps({"data": old_rows[:-1]}))   # the old form without Dec. 31
    assert not RT.iem_final(json.loads((d / "41.00_-80.00_2014.json").read_text()), 2014)


def test_a_failed_request_for_the_past_years_end_keeps_the_old_file_serving(iem):
    d, clock = iem
    clock.at = JAN2
    p = cached(d, 41.0, -80.0, 2026, full_year(2026, date(2026, 12, 24)), asked_to=date(2026, 12, 24))
    before = p.read_bytes()
    b = RT.RequestBudget(10)
    out = RT.iem_daily(41.0, -80.0, [2026], session=Service([404]), budget=b)
    assert p.read_bytes() == before and b.failures == 1 and b.completed == 0
    assert max(out) == date(2026, 12, 24)                              # the file on hand serves as before
    s = Service()
    RT.iem_daily(41.0, -80.0, [2026], session=s, budget=b)             # and the next pass asks again
    assert s.ranges() == [(date(2026, 1, 1), date(2026, 12, 31))]


@pytest.mark.parametrize("code", [503, 429, 403])
def test_a_refusal_counts_as_a_failed_request(iem, code):
    d, clock = iem
    clock.at = JAN2
    p = cached(d, 41.0, -80.0, 2026, full_year(2026, date(2026, 12, 24)), asked_to=date(2026, 12, 24))
    before = p.read_bytes()
    b = RT.RequestBudget(10)
    with pytest.raises(RT.ServiceRefused):
        RT.iem_daily(41.0, -80.0, [2026], session=Service([code]), budget=b)
    assert b.failures == 1 and p.read_bytes() == before


# ---------------------------------------------------------------- a year with no complete day has nothing to ask

def test_on_jan_1_nothing_is_asked_for_the_new_year_and_it_counts_as_held(iem):
    d, _ = iem
    cached(d, 41.0, -80.0, 2026, full_year(2026), fetched="2027-01-01T12:00:00Z")
    s, b = Service(), RT.RequestBudget(10)
    out = RT.iem_daily(41.0, -80.0, [2026, 2027], session=s, budget=b)
    assert s.urls == [] and b.used == 0 and b.failures == 0
    assert not (d / "41.00_-80.00_2027.json").exists() and len(out) == 365
    assert RT.iem_held(41.0, -80.0, [2026, 2027])
    leftover(d, 41.0, -80.0)                                           # the file Jan. 1 left changes nothing today
    assert RT.iem_daily(41.0, -80.0, [2026, 2027], session=s, budget=b) == out and s.urls == []
    assert RT.iem_held(41.0, -80.0, [2026, 2027])
    assert RT.iem_range(2027, date(2027, 1, 1)) is None
    assert RT.iem_range(2026, date(2027, 1, 1)) == (date(2026, 1, 1), date(2026, 12, 31))


def test_on_jan_2_the_new_year_is_asked_as_jan_1_to_jan_1(iem):
    d, clock = iem
    clock.at = JAN2
    cached(d, 41.0, -80.0, 2026, full_year(2026), fetched="2027-01-02T07:00:00Z")
    s = Service()
    out = RT.iem_daily(41.0, -80.0, [2026, 2027], session=s, budget=RT.RequestBudget(10))
    assert s.ranges() == [(date(2027, 1, 1), date(2027, 1, 1))]
    assert out[date(2027, 1, 1)] == rain(date(2027, 1, 1)) and RT.iem_held(41.0, -80.0, [2026, 2027])


# ---------------------------------------------------------------- an answer with nothing of its year

@pytest.mark.parametrize("form", ["row", "none"])
def test_a_jan_1_leftover_is_asked_again_though_an_hour_old_and_never_yields_a_value(iem, form):
    d, clock = iem
    clock.at = JAN2
    cached(d, 41.0, -80.0, 2026, full_year(2026), fetched="2027-01-02T07:00:00Z")
    p = leftover(d, 41.0, -80.0, form=form, at=JAN2)
    assert not RT.iem_held(41.0, -80.0, [2026, 2027])                  # never the year's record
    assert RT.iem_daily(41.0, -80.0, [2026, 2027], offline=True) == RT.iem_values(json.loads(
        (d / "41.00_-80.00_2026.json").read_text()), 2026)             # read offline it gives nothing of 2027
    s = Service(missing={date(2027, 1, 1)})                            # the service has no value for the day yet
    RT.iem_daily(41.0, -80.0, [2027], session=s, fresh_s=7 * 86400)
    assert s.ranges() == [(date(2027, 1, 1), date(2027, 1, 1))]
    assert not RT.iem_held(41.0, -80.0, [2027])
    s2 = Service()                                                     # still nothing of the year: asked again
    out = RT.iem_daily(41.0, -80.0, [2027], session=s2, fresh_s=7 * 86400)
    assert len(s2.urls) == 1 and out == {date(2027, 1, 1): rain(date(2027, 1, 1))}
    assert json.loads(p.read_text())["source"].endswith("/2027-01-01/2027-01-01/41.00/-80.00/json")


def test_a_current_year_file_with_a_value_waits_its_age_as_before(iem):
    d, clock = iem
    clock.at = datetime(2027, 3, 10, 15, 0, tzinfo=UTC)
    cached(d, 41.0, -80.0, 2027, full_year(2027, date(2027, 3, 5)), asked_to=date(2027, 3, 5),
           fetched="2027-03-06T15:00:00Z", mtime=datetime(2027, 3, 6, 15, 0, tzinfo=UTC))
    s = Service()
    RT.iem_daily(41.0, -80.0, [2027], session=s, fresh_s=7 * 86400)
    assert s.urls == []                                                # four days old: fresh
    RT.iem_daily(41.0, -80.0, [2027], session=s, fresh_s=3 * 86400)
    assert s.ranges() == [(date(2027, 1, 1), date(2027, 3, 9))]        # older than fresh_s: asked


# ---------------------------------------------------------------- a row dated outside its file's year

def test_a_row_of_another_year_is_never_read_with_or_without_a_value(iem):
    d, clock = iem
    clock.at = JAN2
    rows = [(date(2026, 12, 31), 0.8), (date(2026, 12, 30), None), (date(2028, 1, 1), 0.2)]
    cached(d, 41.0, -80.0, 2027, rows, asked_to=date(2026, 12, 31), mtime=JAN2 - timedelta(minutes=5))
    assert RT.iem_values(json.loads((d / "41.00_-80.00_2027.json").read_text()), 2027) == {}
    assert RT.iem_daily(41.0, -80.0, [2027], offline=True) == {}
    assert not RT.iem_held(41.0, -80.0, [2027])
    s = Service()
    RT.iem_daily(41.0, -80.0, [2027], session=s, fresh_s=7 * 86400)    # holds nothing of 2027: asked again
    assert len(s.urls) == 1


# ---------------------------------------------------------------- a leap year

def test_a_leap_years_feb_29_and_dec_31(iem):
    d, clock = iem
    clock.at = datetime(2029, 1, 2, 12, 0, tzinfo=UTC)
    assert RT.iem_range(2028, date(2028, 3, 1)) == (date(2028, 1, 1), date(2028, 2, 29))
    assert RT.iem_range(2029, date(2029, 1, 1)) is None
    cached(d, 41.0, -80.0, 2028, full_year(2028, date(2028, 12, 30)), asked_to=date(2028, 12, 30))
    s, b = Service(), RT.RequestBudget(5)
    out = RT.iem_daily(41.0, -80.0, [2028], session=s, budget=b)
    assert s.ranges() == [(date(2028, 1, 1), date(2028, 12, 31))] and b.completed == 1
    assert len(out) == 366 and date(2028, 2, 29) in out and date(2028, 12, 31) in out
    assert R.short_years([out], [2028], date(2028, 12, 31), date(2029, 1, 2)) == []


# ---------------------------------------------------------------- the daily pass on the real reader

PERMIT_POINTS = {"P0": [(41.0, -80.0)], "P1": [(42.0, -80.0)]}
OLD = {p: {"permit": p, "usable": True, "possible_in": 0.25, "method_version": R.METHOD_VERSION} for p in PERMIT_POINTS}
PREV = {"method_version": R.METHOD_VERSION, "permits": OLD}


def pass_world():
    """Two operators, each reporting an overflow after every storm from 2025 to mid-December 2026."""
    storms = [x for x in days(date(2025, 1, 1), date(2026, 12, 15)) if rain(x) >= 0.1]
    recs, outfalls = [], []
    for p, pts in PERMIT_POINTS.items():
        recs += [{"event_type": "cso", "npdes_permit": p, "outfall_id": "CSO1",
                  "started_at": f"{x.isoformat()}T12:00:00-06:00"} for x in storms]
        outfalls += [{"permit": p, "lat": a, "lon": b, "name": f"Op {p}", "state": "OH"} for a, b in pts]
    return recs, outfalls


def run_history(tmp_path, monkeypatch, at: datetime, service: Service, prev=None, budget=100):
    import requests
    monkeypatch.setattr(requests, "Session", lambda: service)
    recs, outfalls = pass_world()
    return R.build(budget=budget, today=at.date(), now=at, sources=[("oh-src", recs)], outfalls=outfalls, skip=set(),
                   prev=prev or {}, by_discharger={}, rules={}, live_history={}, out_path=tmp_path / "levels.json")


def seed_short_2026(d: Path):
    """The state of 2027-01-01: 2025 final, 2026 read to Dec. 24 (358 days: short), the Jan. 1 leftover for 2027."""
    for pts in PERMIT_POINTS.values():
        for a, b in pts:
            cached(d, a, b, 2025, full_year(2025))
            cached(d, a, b, 2026, full_year(2026, date(2026, 12, 24)), asked_to=date(2026, 12, 24))
            leftover(d, a, b)


def test_the_pass_on_jan_1_asks_nothing_and_keeps_the_short_operators(iem, tmp_path, monkeypatch):
    d, _ = iem
    seed_short_2026(d)
    s = Service()
    out = run_history(tmp_path, monkeypatch, JAN1, s, prev=PREV)
    assert s.urls == [] and out["run"]["requests"] == 0
    assert all(out["permits"][p] == OLD[p] for p in PERMIT_POINTS)
    assert out["run"]["not_read_by"] == {"year_short": 2}


def test_the_pass_after_the_cutoff_completes_the_year_just_ended_and_computes_every_operator(iem, tmp_path,
                                                                                             monkeypatch):
    d, clock = iem
    seed_short_2026(d)
    clock.at = datetime(2027, 1, 2, 7, 0, tzinfo=UTC)
    s = Service()
    out = run_history(tmp_path, monkeypatch, clock.at, s, prev=PREV)
    assert s.ranges() == [(date(2026, 1, 1), date(2026, 12, 31)), (date(2027, 1, 1), date(2027, 1, 1))] * 2
    assert out["run"]["requests_by_year"] == {"2026": 2, "2027": 2} and out["run"]["past_years_completed"] == 2
    assert out["run"]["not_read"] == 0 and out["run"]["failures"] == 0
    assert all(out["permits"][p]["usable"] and out["permits"][p] != OLD[p] for p in PERMIT_POINTS)
    s2 = Service()                                                              # everything final: no request
    again = run_history(tmp_path, monkeypatch, clock.at, s2)
    assert s2.urls == [] and again["run"]["requests"] == 0 and again["run"]["not_read"] == 0


def test_without_asking_the_short_2026_files_keep_every_operator_on_its_previous_entry(iem, tmp_path, monkeypatch):
    """The state of 2027-01-01 read from the cache alone: 2026 holds 358 days at each point, so no operator is
    computed."""
    d, _ = iem
    seed_short_2026(d)
    out = R.build(offline=True, today=JAN1.date(), now=JAN1, sources=[("oh-src", pass_world()[0])],
                  outfalls=pass_world()[1], skip=set(), prev=PREV, by_discharger={}, rules={}, live_history={},
                  write=False)
    assert all(out["permits"][p] == OLD[p] for p in PERMIT_POINTS)
    assert out["run"]["not_read_by"] == {"year_short": 2}


def test_a_failed_request_for_the_past_years_end_keeps_the_previous_entry_and_the_old_file(iem, tmp_path, monkeypatch):
    d, clock = iem
    clock.at = JAN2
    seed_short_2026(d)
    # the old 2026 file of P1 is long enough to compute from (Dec. 30, 364 days): a failed request still keeps P1 back
    p1 = cached(d, 42.0, -80.0, 2026, full_year(2026, date(2026, 12, 30)), asked_to=date(2026, 12, 30))
    before = p1.read_bytes()
    s = Service([200, 200, 404])                                                # P0's two years, then P1's 2026 fails
    out = run_history(tmp_path, monkeypatch, JAN2, s, prev=PREV)
    assert out["permits"]["P1"] == OLD["P1"] and p1.read_bytes() == before
    assert out["permits"]["P0"]["usable"] and out["permits"]["P0"] != OLD["P0"]
    assert out["run"]["not_read_by"] == {"request_failed": 1} and out["run"]["failures"] == 1


@pytest.mark.parametrize("code", [503, 429, 403])
def test_a_refusal_keeps_the_operators_previous_entry(iem, tmp_path, monkeypatch, code):
    d, clock = iem
    clock.at = JAN2
    seed_short_2026(d)
    for pts in PERMIT_POINTS.values():          # 2026 long enough to compute from: only the failure keeps P0 back
        for a, b in pts:
            cached(d, a, b, 2026, full_year(2026, date(2026, 12, 30)), asked_to=date(2026, 12, 30))
            cached(d, a, b, 2027, [(date(2027, 1, 1), 0.0)], fetched="2027-01-02T07:00:00Z",
                   mtime=JAN2 - timedelta(hours=1))
    s = Service([code])
    out = run_history(tmp_path, monkeypatch, JAN2, s, prev=PREV)
    assert out["run"]["stopped"].startswith("ServiceRefused at P0") and out["run"]["failures"] == 1
    assert out["permits"]["P0"] == OLD["P0"] and out["run"]["not_read_by"]["request_failed"] == 1
    assert out["permits"]["P1"]["usable"] and out["permits"]["P1"] != OLD["P1"]   # read from the cache as before


def test_the_budget_is_honoured_when_both_years_need_asking(iem, tmp_path, monkeypatch):
    d, clock = iem
    clock.at = JAN2
    seed_short_2026(d)
    s = Service()
    out = run_history(tmp_path, monkeypatch, JAN2, s, prev=PREV, budget=3)
    assert len(s.urls) == 3 and out["run"]["requests"] == 3 and out["run"]["stopped"].startswith("BudgetSpent")
    assert s.ranges() == [(date(2026, 1, 1), date(2026, 12, 31)), (date(2027, 1, 1), date(2027, 1, 1)),
                          (date(2026, 1, 1), date(2026, 12, 31))]
    assert out["run"]["requests_by_year"] == {"2026": 2, "2027": 1}
    assert out["permits"]["P0"]["usable"] and out["permits"]["P0"] != OLD["P0"]
    assert out["permits"]["P1"] == OLD["P1"] and out["run"]["not_read_by"] == {"year_not_held": 1}
    s2 = Service()                                                              # the next pass: P1's 2027 alone
    out2 = run_history(tmp_path, monkeypatch, JAN2, s2, prev=out, budget=3)
    assert s2.ranges() == [(date(2027, 1, 1), date(2027, 1, 1))] and out2["run"]["not_read"] == 0


# ---------------------------------------------------------------- the separate-sewer pass

def sso_kw(today, now):
    from test_rain_sso import GRADES, recency_records, records, rules_on
    al, late, quiet = recency_records()
    return dict(today=today, now=now, sources=[("al-adem", records() + al), ("al-late-feed", late),
                                               ("al-quiet-feed", quiet)], rules=rules_on(),
                operator_of=lambda r: r.get("discharger_id"), placements={}, grades=GRADES, write=False)


def test_the_separate_sewer_pass_carries_an_operator_whose_request_failed():
    from test_rain_sso import DAILY, NOW, TODAY
    kw = sso_kw(TODAY, NOW)
    first = SS.build(reader=lambda *a: dict(DAILY), have=lambda *a: True, prev={}, **kw)
    assert first["operators"]["al-wet"]["read"]

    def failing(lat, lon, years, offline, budget):
        if budget is not None:
            budget.failures += 1                                                # a request at its points failed
        return dict(DAILY)
    out = SS.build(reader=failing, have=lambda *a: True, prev=first, **kw)
    assert out["operators"]["al-wet"]["carried"]["why"] == "the rain record was not read this pass"
    assert {k: v for k, v in out["operators"]["al-wet"].items() if k != "carried"} == first["operators"]["al-wet"]


def sso_cache(d: Path, daily, upto: date, fetched: str, mtime=None):
    """Every point-year the reader asks for, filled from the synthetic record up to `upto` (later days of a year
    dry), so the real reader reads the same record the stubbed one gives; mtime: the files' age."""
    def reader(lat, lon, years, offline, budget):
        for y in years:
            p = d / f"{lat:.2f}_{lon:.2f}_{y}.json"
            if y <= upto.year and not p.exists():
                end = min(date(y, 12, 31), upto)
                cached(d, lat, lon, y, [(x, daily.get(x, 0.0)) for x in days(date(y, 1, 1), end)], asked_to=end,
                       fetched=fetched, mtime=mtime)
        return RT.iem_daily(lat, lon, years, offline=offline, budget=budget, fresh_s=R.FRESH_S)
    return reader


@pytest.mark.parametrize("code", [503, 429, 403])
def test_the_separate_sewer_pass_carries_an_operator_whose_request_was_refused(iem, monkeypatch, code):
    import requests
    from test_rain_sso import DAILY, NOW, TODAY
    d, clock = iem
    clock.at = NOW
    kw = sso_kw(TODAY, NOW)
    first = SS.build(reader=lambda *a: dict(DAILY), have=lambda *a: True, prev={}, **kw)
    # the current year's files are eight days old: the first operator's first point asks 2026 and is refused
    reader = sso_cache(d, DAILY, date(2026, 11, 14), "2026-11-08T12:00:00Z", mtime=NOW - timedelta(days=8))
    s = Service([code])
    monkeypatch.setattr(requests, "Session", lambda: s)
    out = SS.build(reader=reader, have=RT.iem_held, prev=first, **kw)
    assert out["run"]["stopped"].startswith("ServiceRefused")
    carried = [op for op, e in out["operators"].items() if e.get("carried")]
    assert carried and all({k: v for k, v in out["operators"][op].items() if k != "carried"}
                           == first["operators"][op] for op in carried)
    assert len(s.urls) == 1


def test_the_separate_sewer_pass_carries_an_operator_whose_year_is_not_held_after_a_read(iem, monkeypatch):
    """Jan. 2: the service answers 2027 with a row for Jan. 1 and no value; the operator is carried, not recomputed."""
    import requests
    from test_rain_sso import DAILY, NOW, TODAY
    d, clock = iem
    clock.at = JAN2
    first = SS.build(reader=lambda *a: dict(DAILY), have=lambda *a: True, prev={}, **sso_kw(TODAY, NOW))
    reader = sso_cache(d, DAILY, date(2026, 12, 31), "2027-01-02T07:00:00Z")   # every past year final
    s = Service(missing={date(2027, 1, 1)})
    monkeypatch.setattr(requests, "Session", lambda: s)
    out = SS.build(reader=reader, have=RT.iem_held, prev=first, **sso_kw(JAN2.date(), JAN2))
    assert s.urls and all(r == (date(2027, 1, 1), date(2027, 1, 1)) for r in s.ranges())
    e = out["operators"]["al-wet"]
    assert e["carried"] and {k: v for k, v in e.items() if k != "carried"} == first["operators"]["al-wet"]
    assert out["counts"]["read"] == 0
