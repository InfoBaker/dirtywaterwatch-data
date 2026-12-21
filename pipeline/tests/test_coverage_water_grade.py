"""The sentence on a water's status card (export/coverage.py water_grade): every form pinned whole, the mixed forms
for waters with totals and dated reports, and the limit said once per card. Run from pipeline/:
python -m pytest tests/test_coverage_water_grade.py -q
"""
from __future__ import annotations

import itertools
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from export import coverage as C  # noqa: E402

NOW = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)
D = timedelta(days=1)
LIMITS = ("may still happen", "may have happened")


def fig(records=10, dated=None, latest=None, lag=None, monthly=0.0, annual=0.0):
    return {"records_12m": records, "dated_share": dated, "latest_dated": C.iso(latest) if latest else None,
            "lag_days": lag, "monthly_share": monthly, "annual_share": annual}


def state_none():
    """The real state sentence for a state with no records in the window (it carries the limit)."""
    return C.grade_of("CT", fig(records=0), NOW)


def state_fresh():
    """The real state sentence for a fresh dated state (it does not carry the limit)."""
    return C.grade_of("MA", fig(records=5, dated=1.0, latest=NOW - 2 * D, lag=1.0), NOW)


def test_the_state_sentences_used_below_are_the_ones_meant():
    assert state_none()[0] == "No public reports" and any(x in state_none()[1] for x in LIMITS)
    assert state_fresh()[0] == "Dated reports" and not any(x in state_fresh()[1] for x in LIMITS)


def test_no_records_with_a_state_sentence_that_carries_the_limit():
    g, s = state_none()
    assert C.water_grade(fig(records=0), (g, s), NOW) == (
        "No public reports",
        "No report we read names this water in the last 12 months. Connecticut has published no sewage overflow "
        "reports we can read in the last 12 months, so the map shows no recent discharges there; discharges may still "
        "happen.")


def test_no_records_with_a_state_sentence_without_the_limit():
    g, s = state_fresh()
    assert C.water_grade(fig(records=0), (g, s), NOW) == (
        "Dated reports",
        "No report we read names this water in the last 12 months; discharges may still happen. Massachusetts "
        "publishes dated overflow reports; the newest is from Nov 1, 2026.")


def test_no_records_without_a_state_sentence():
    assert C.water_grade(fig(records=0), None, NOW) == (
        "No public reports", "No report we read names this water in the last 12 months; discharges may still happen.")
    assert C.water_grade(fig(records=0), ("No public reports", ""), NOW) == (
        "No public reports", "No report we read names this water in the last 12 months; discharges may still happen.")


def test_dated_fresh():
    assert C.water_grade(fig(dated=1.0, latest=NOW - 2 * D, lag=1.0), None, NOW) == (
        "Dated reports", "Dated reports are published for this water; the newest is from Nov 1, 2026.")


def test_dated_delayed_with_a_latest_date():
    assert C.water_grade(fig(dated=0.9, latest=NOW - 30 * D), None, NOW) == (
        "Dated reports, delayed",
        "Dated reports are published for this water; the newest is from Oct 4, 2026. A quiet map here can mean a "
        "report has not appeared yet.")
    # delayed by the lag alone, newest recent
    assert C.water_grade(fig(dated=0.9, latest=NOW - 2 * D, lag=20.0), None, NOW) == (
        "Dated reports, delayed",
        "Dated reports are published for this water; the newest is from Nov 1, 2026. A quiet map here can mean a "
        "report has not appeared yet.")


def test_dated_delayed_without_a_latest_date():
    assert C.water_grade(fig(dated=0.9), None, NOW) == (
        "Dated reports, delayed",
        "Dated reports are published for this water. A quiet map here can mean a report has not appeared yet.")


MONTHLY_ONLY = ("Only monthly totals are reported for this water: the number of days with a discharge, without their "
                "dates. A quiet map here means no dated report on file; discharges may still happen.")
MONTHLY_MIXED = ("The reports we read for this water include monthly totals and dated reports, so the map can show "
                 "dated discharges here; more discharges may have happened.")
ANNUAL_ONLY = ("Only yearly totals are reported for this water. A quiet map here means no dated report on file; "
               "discharges may still happen.")
ANNUAL_MIXED = ("The reports we read for this water include yearly totals and dated reports, so the map can show "
                "dated discharges here; more discharges may have happened.")


@pytest.mark.parametrize("dated", [0, 0.0, None])
def test_totals_without_dated_reports_say_only(dated):
    assert C.water_grade(fig(dated=dated, monthly=1.0), None, NOW) == ("Monthly totals only", MONTHLY_ONLY)
    assert C.water_grade(fig(dated=dated, annual=1.0), None, NOW) == ("Annual totals only", ANNUAL_ONLY)


@pytest.mark.parametrize("dated", [0.0069, 0.44, 0.8])
def test_totals_with_dated_reports_say_the_mix(dated):
    assert dated <= C.DATED_OVER
    latest = NOW - 2 * D
    assert C.water_grade(fig(dated=dated, latest=latest, monthly=1 - dated), None, NOW) == (
        "Monthly totals only", MONTHLY_MIXED)
    assert C.water_grade(fig(dated=dated, latest=latest, annual=1 - dated), None, NOW) == (
        "Annual totals only", ANNUAL_MIXED)


def test_the_fallback():
    assert C.water_grade(fig(dated=0.5, latest=NOW - 2 * D), None, NOW) == (
        "Dated reports, delayed",
        "Few reports for this water carry a date; a quiet map here can mean a report has not appeared yet.")


def test_no_output_gives_a_verdict_or_says_the_limit_twice():
    states = [None, ("No public reports", ""), state_none(), state_fresh(),
              C.grade_of("NJ", fig(dated=0.0, monthly=1.0), NOW),
              C.grade_of("NJ", fig(dated=0.3, latest=NOW - 2 * D, monthly=0.7), NOW)]
    seen = set()
    for records, dated, latest, lag, monthly, annual, sg in itertools.product(
            [0, 10], [None, 0, 0.0069, 0.44, 0.8, 0.9, 1.0], [None, NOW - 2 * D, NOW - 40 * D], [None, 1.0, 20.0],
            [0.0, 0.5, 1.0], [0.0, 0.5, 1.0], states):
        _, s = C.water_grade(fig(records, dated, latest, lag, monthly, annual), sg, NOW)
        seen.add(s)
        low = s.lower()
        for bad in ("does not mean", ", not no discharge", "safe", "clean"):
            assert bad not in low, s
        assert sum(low.count(x) for x in LIMITS) <= 1, s
    assert len(seen) >= 12


NONE = "No report we read names this water in the last 12 months"


def test_one_dated_report_among_twenty_thousand_totals_is_still_a_mix():
    # the share rounds to zero at four places; the count of dated reports decides
    for branch, grade, mixed, only in (("monthly", "Monthly totals only", MONTHLY_MIXED, MONTHLY_ONLY),
                                       ("annual", "Annual totals only", ANNUAL_MIXED, ANNUAL_ONLY)):
        f = fig(records=20001, dated=round(1 / 20001, 4), latest=NOW - 2 * D, **{branch: 1.0})
        assert f["dated_share"] == 0.0
        assert C.water_grade({**f, "dated": 1}, None, NOW) == (grade, mixed)
        assert C.water_grade({**f, "dated": 0}, None, NOW) == (grade, only)
        assert C.water_grade(f, None, NOW) == (grade, only)     # figures without a count: the share is all there is
    nj = fig(records=20001, dated=0.0, latest=NOW - 2 * D, monthly=1.0)
    assert C.grade_of("NJ", {**nj, "dated": 1}, NOW)[1] == (
        "The reports we read for New Jersey include monthly totals and dated overflow reports, so the map can show "
        "dated discharges there; more discharges may have happened.")
    assert C.grade_of("NJ", {**nj, "dated": 0}, NOW)[1] == (
        "New Jersey publishes monthly totals and no dated reports, so the map shows no dated discharges there; "
        "discharges may still happen.")
    me = fig(records=20001, dated=0.0, latest=NOW - 2 * D, annual=1.0)
    assert C.grade_of("ME", {**me, "dated": 1}, NOW)[1] == (
        "The reports we read for Maine include yearly totals and dated overflow reports, so the map can show dated "
        "discharges there; more discharges may have happened.")
    assert C.grade_of("ME", {**me, "dated": 0}, NOW)[1] == (
        "Maine publishes yearly overflow totals without individual dates, so the map shows no dated discharges "
        "there; the totals record reported discharges.")


def test_the_built_figures_carry_the_count_the_grades_read():
    evs = [{"source_id": "s", "time_precision": "month"}] * 3
    f = C._figures(evs, [], {}, {}, {}, ["s"])
    assert f["dated"] == 0 and f["records_12m"] == 3 and C._any_dated(f) is False
    assert C._any_dated({"dated": 1, "dated_share": 0.0}) is True
    assert C._any_dated({"dated_share": 0.0069}) is True and C._any_dated({"dated_share": None}) is False


def test_no_record_cards_whole_with_each_kind_of_state_sentence():
    mixed_nj = C.grade_of("NJ", fig(dated=0.3, latest=NOW - 2 * D, monthly=0.7), NOW)
    assert C.water_grade(fig(records=0), mixed_nj, NOW) == (
        "Monthly totals only",
        "No report we read names this water in the last 12 months. The reports we read for New Jersey include monthly "
        "totals and dated overflow reports, so the map can show dated discharges there; more discharges may have "
        "happened.")
    mixed_me = C.grade_of("ME", fig(dated=0.01, latest=NOW - 2 * D, annual=0.99), NOW)
    assert C.water_grade(fig(records=0), mixed_me, NOW) == (
        "Annual totals only",
        "No report we read names this water in the last 12 months. The reports we read for Maine include yearly totals "
        "and dated overflow reports, so the map can show dated discharges there; more discharges may have happened.")
    only_nj = C.grade_of("NJ", fig(dated=0.0, monthly=1.0), NOW)
    assert C.water_grade(fig(records=0), only_nj, NOW) == (
        "Monthly totals only",
        "No report we read names this water in the last 12 months. New Jersey publishes monthly totals and no dated "
        "reports, so the map shows no dated discharges there; discharges may still happen.")
    only_me = C.grade_of("ME", fig(dated=0.0, annual=1.0), NOW)
    assert C.water_grade(fig(records=0), only_me, NOW) == (
        "Annual totals only",
        "No report we read names this water in the last 12 months; discharges may still happen. Maine publishes yearly "
        "overflow totals without individual dates, so the map shows no dated discharges there; the totals record "
        "reported discharges.")
    refused_tn = C.grade_of("TN", fig(records=0), NOW, unread="refused")
    assert C.water_grade(fig(records=0), refused_tn, NOW) == (
        "Dated reports, delayed",
        "No report we read names this water in the last 12 months. Tennessee publishes dated overflow reports on a "
        "server that refuses this site's requests, so the map shows none of those reports yet; discharges may still "
        "happen. The advisories and the rain caution this site can read are still shown.")
    delayed_ma = C.grade_of("MA", fig(records=5, dated=1.0, latest=NOW - 20 * D), NOW)
    assert C.water_grade(fig(records=0), delayed_ma, NOW) == (
        "Dated reports, delayed",
        "No report we read names this water in the last 12 months; discharges may still happen. Massachusetts "
        "publishes dated reports, but the newest is from Oct 14, 2026; a quiet map in Massachusetts can mean a report "
        "has not appeared yet.")
    few_ma = C.grade_of("MA", fig(records=5, dated=0.5, latest=NOW - 2 * D), NOW)
    assert C.water_grade(fig(records=0), few_ma, NOW) == (
        "Dated reports, delayed",
        "No report we read names this water in the last 12 months; discharges may still happen. Few of the reports in "
        "Massachusetts carry a date; a quiet map there can mean a report has not appeared yet.")
    indiana = C.grade_of("IN", fig(dated=0.07, latest=NOW - 2 * D, monthly=0.93), NOW, federal=True)
    card = C.water_grade(fig(records=0), indiana, NOW)[1]
    assert card == f"{NONE}. {indiana[1]}" and card.count("may have happened") == 1 and "may still happen" not in card


def _state_variants():
    late, recent = NOW - 20 * D, NOW - 2 * D
    return {
        "unreadable, failing": C.grade_of("TN", fig(records=0), NOW, unread="failing"),
        "unreadable, refused": C.grade_of("TN", fig(records=0), NOW, unread="refused"),
        "dated, federal": C.grade_of("NM", fig(records=5, dated=1.0, latest=recent, lag=1.0), NOW, federal=True),
        "dated, one operator": C.grade_of("OR", fig(records=5, dated=1.0, latest=recent, lag=1.0), NOW,
                                          operator="City of Portland"),
        "delayed, no date": C.grade_of("MA", fig(records=5, dated=1.0), NOW),
        "delayed, with a lag": C.grade_of("VA", fig(records=5, dated=1.0, latest=late, lag=9.0), NOW),
        "delayed, in batches": C.grade_of("TX", {**fig(records=5, dated=1.0, latest=NOW - 90 * D),
                                                 "published_in_batches": True}, NOW),
        "Indiana, totals only": C.grade_of("IN", fig(dated=0.0, monthly=1.0), NOW, federal=True),
        "Indiana, mixed": C.grade_of("IN", fig(dated=0.07, latest=recent, monthly=0.93), NOW, federal=True),
        "no records": state_none(),
        "dated, fresh": state_fresh(),
    }


@pytest.mark.parametrize("kind", sorted(_state_variants()))
def test_the_no_record_card_with_every_state_variant_says_the_limit_once(kind):
    grade, s = _state_variants()[kind]
    assert s, kind
    carries = any(x in s for x in LIMITS)
    card = C.water_grade(fig(records=0), (grade, s), NOW)
    assert card == (grade, f"{NONE}. {s}" if carries else f"{NONE}; discharges may still happen. {s}")
    assert sum(card[1].count(x) for x in LIMITS) == 1, card[1]


def test_the_state_variants_cover_both_kinds():
    kinds = {k: any(x in s for x in LIMITS) for k, (_, s) in _state_variants().items()}
    assert kinds["unreadable, failing"] and kinds["unreadable, refused"] and kinds["Indiana, totals only"]
    assert kinds["Indiana, mixed"] and kinds["no records"]
    assert not kinds["dated, federal"] and not kinds["dated, one operator"] and not kinds["delayed, no date"]
    assert not kinds["delayed, with a lag"] and not kinds["delayed, in batches"] and not kinds["dated, fresh"]
