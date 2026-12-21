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
