"""A bare "Inner Harbor" is placed by the reporting town, never by name alone (2026-11-28).

Gloucester's MassDEP portal report 88c339ce-f936-48aa-b780-08e94d4efb94 names its water 'Inner harbor (SSO 009)'.
The crosswalk's row INNER HARBOR missed it (the portal text carries the outfall in brackets), and the status
resolver then read the bare alias 'Inner Harbor' of boston-inner-harbor-ma and placed it in Boston. Now the bare
name has a no-slug row and is placed only by the reporting town's row (INNER HARBOR@GLOUCESTER, @BOSTON), the
bracketed note is dropped for the lookup, and Boston's record no longer carries the bare alias. Data tests on the
files as committed; no network.
Run from pipeline/: python -m pytest tests/test_ma_inner_harbor.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import status as S  # noqa: E402
from common import event  # noqa: E402
from ingest import ma_massdep as M  # noqa: E402

LIVE_TEXT = "Inner harbor (SSO 009)"     # the portal's waterBody on report 88c339ce-..., CITY OF GLOUCESTER


@pytest.fixture(scope="module")
def cw():
    return M.load_crosswalk()


@pytest.fixture(scope="module")
def ma_waters():
    return M.load_waters()


@pytest.fixture(scope="module")
def waters():
    return S.load_waters()


@pytest.fixture(scope="module")
def resolver(waters):
    old = S._STATES         # module state: put back, so later test files see what they would alone
    S._STATES = S.derive_states(waters, S.load_rules())
    yield S.make_resolver(waters)
    S._STATES = old


@pytest.mark.parametrize("text", [LIVE_TEXT, "INNER HARBOR (SSO 009)", "inner harbor (cso 002)", "Inner Harbor",
                                  "INNER HARBOR", "Inner Harbor (SSO 009) ", "HARBOR COVE"])
@pytest.mark.parametrize("town", ["GLOUCESTER", "Gloucester"])
def test_gloucesters_inner_harbor_is_gloucester_harbor(cw, ma_waters, text, town):
    slugs, match, note = M.resolve_water([("portal", text)], town, None, cw, ma_waters)
    assert slugs == ["gloucester-harbor-ma"] and match == "name" and note["via"] == "crosswalk on portal waterbody"


@pytest.mark.parametrize("text,slug", [("INNER HARBOR", "boston-inner-harbor-ma"),
                                       ("Inner Harbor (BOS010)", "boston-inner-harbor-ma"),
                                       ("BOSTON INNER HARBOR", "boston-inner-harbor-ma"),
                                       ("LITTLE MYSTIC CHANNEL", "boston-inner-harbor-ma")])
def test_bostons_inner_harbor_stays_in_boston(cw, ma_waters, text, slug):
    slugs, match, _ = M.resolve_water([("portal", text)], "BOSTON", None, cw, ma_waters)
    assert slugs == [slug] and match == "name"


@pytest.mark.parametrize("text", [LIVE_TEXT, "INNER HARBOR", "Inner Harbor", "HARBOR COVE"])
@pytest.mark.parametrize("town", ["FALMOUTH", "NEW BEDFORD", None])
def test_a_bare_inner_harbor_from_another_town_stays_unplaced(cw, ma_waters, text, town):
    slugs, match, note = M.resolve_water([("portal", text)], town, None, cw, ma_waters)
    assert slugs == [] and match == "none" and note.get("no_slug")


def test_a_town_row_still_needs_its_town_in_other_names(cw, ma_waters):
    """The bracket rule reaches the existing NAME@TOWN rows too: Springfield's Mill River with a note."""
    slugs, _, _ = M.resolve_water([("portal", "Mill River (CSO 017)")], "SPRINGFIELD", None, cw, ma_waters)
    assert slugs == ["mill-river-springfield-ma"]
    slugs, _, note = M.resolve_water([("portal", "Mill River (CSO 017)")], "NORTHAMPTON", None, cw, ma_waters)
    assert slugs == [] and note.get("no_slug")


def test_boston_inner_harbor_no_longer_carries_the_bare_alias(waters):
    aliases = [S.norm_name(a) for a in waters["boston-inner-harbor-ma"].get("aliases") or []]
    assert "inner harbor" not in aliases
    assert "little mystic channel" in aliases and "reserved channel" in aliases


def _ma_event(text, town, slugs=(), match=None):
    return event(source_id="ma-massdep", source_record_id=f"{text}@{town}", event_type="sso", status="ended",
                 waterbody_text=text, water_slugs=list(slugs), water_match=match,
                 raw={"state": "MA", "municipality": town})


@pytest.mark.parametrize("town", ["GLOUCESTER", "FALMOUTH", "WORCESTER"])
def test_the_status_resolver_never_reads_a_bare_inner_harbor_as_bostons(resolver, town):
    pl = resolver.resolve(_ma_event(LIVE_TEXT, town))
    assert "boston-inner-harbor-ma" not in (pl.get("water_slugs") or [])
    pl = resolver.resolve(_ma_event("Inner Harbor", town))
    assert "boston-inner-harbor-ma" not in (pl.get("water_slugs") or [])


def test_the_status_resolver_keeps_the_ingesters_gloucester_placement(resolver):
    pl = resolver.resolve(_ma_event(LIVE_TEXT, "GLOUCESTER", ["gloucester-harbor-ma"], "name"))
    assert pl["water_slugs"] == ["gloucester-harbor-ma"]


@pytest.mark.parametrize("text", ["Boston Inner Harbor", "BOSTON INNER HARBOR"])
def test_the_status_resolver_still_reads_boston_inner_harbor_by_its_name(resolver, text):
    pl = resolver.resolve(_ma_event(text, "BOSTON"))
    assert pl["water_slugs"] == ["boston-inner-harbor-ma"] and pl["water_match"] == "name"
