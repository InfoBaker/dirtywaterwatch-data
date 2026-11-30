"""A generic or shared water name places a report with no point only where its town agrees (2026-11-29).

After Gloucester's "Inner harbor (SSO 009)" went to Boston's Inner Harbor (tests/test_ma_inner_harbor.py), the same
weakness was closed for the other names that do not by themselves say which water a report means:

- a bare branch name ("North Branch", "W Branch", "South Fork", "North Branch River"), which about thirty records carry
  as an alias for their own river (build/status.py GENERIC_BRANCH);
- Massachusetts' "Town River" (West Bridgewater and Bridgewater; Quincy's Town River has no record) and "West River"
  (Upton) (PLACE_TIE_NAMES), in the status resolver and in the MassDEP crosswalk (rows scoped to the record's towns).

Such a name is used for a report with no point only when the report's or the discharger's town is among the record's
towns, or (COUNTY_STATES) the county the report gives is one the record reaches; otherwise the report stays unplaced.
A report with a point is judged by its point as before. Data tests on the files as committed; no network.
Run from pipeline/: python -m pytest tests/test_town_check_names.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import status as S  # noqa: E402
from common import event  # noqa: E402
from ingest import ma_massdep as M  # noqa: E402


@pytest.fixture(scope="module")
def waters():
    return S.load_waters()


@pytest.fixture(scope="module")
def resolver(waters):
    old = S._STATES         # module state: put back, so later test files see what they would alone
    S._STATES = S.derive_states(waters, S.load_rules())
    yield S.make_resolver(waters)
    S._STATES = old


def _ev(text, state, town=None, county=None, lat=None, lon=None, n=[0]):
    n[0] += 1
    raw = {"state": state}
    if town:
        raw["municipality"] = town
    if county:
        raw["county"] = county
    return event(source_id=f"{state.lower()}-test", source_record_id=f"town-check-{n[0]}", event_type="sso",
                 status="ended", waterbody_text=text, lat=lat, lon=lon, raw=raw)


def _slugs(resolver, ev):
    return resolver.resolve(ev).get("water_slugs") or []


# --- the rule's names ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("n", ["north branch", "w branch", "n branch", "south fork", "middle prong", "west fork",
                               "east branch", "north branch river", "south fork creek"])
def test_branch_names_need_a_tie(resolver, n):
    assert resolver.needs_place_tie(n, "VT")


@pytest.mark.parametrize("n", ["north branch winooski river", "west branch herbert run", "winooski river",
                               "mill river", "branch", "west river", "town river"])
def test_named_waters_need_no_tie_outside_the_list(resolver, n):
    assert not resolver.needs_place_tie(n, "VT")


@pytest.mark.parametrize("n", ["town river", "west river"])
def test_massachusetts_shared_names_need_a_tie(resolver, n):
    assert resolver.needs_place_tie(n, "MA")


@pytest.mark.parametrize("slug,n", [("west-fork-river-wv", "west fork river"), ("north-fork-river-mo", "north fork river"),
                                    ("middle-fork-river-wv", "middle fork river")])
def test_a_branch_name_with_a_kind_word_that_is_the_records_own_name_needs_no_tie(resolver, slug, n):
    """West Virginia's West Fork River is a river's proper name: a report naming it with no point is placed as before."""
    assert not resolver.needs_place_tie(n, slug[-2:].upper(), slug)
    got = _slugs(resolver, _ev(n.title(), slug[-2:].upper(), town="Nowhereville"))
    assert slug in got


def test_the_same_words_as_an_alias_still_need_a_tie(resolver):
    """'North Branch River' is an alias of the North Branch Winooski River, not its name."""
    assert resolver.needs_place_tie("north branch river", "VT", "north-branch-winooski-river-vt")
    assert "north-branch-winooski-river-vt" not in _slugs(resolver, _ev("North Branch River", "VT", town="Barre"))


@pytest.mark.parametrize("slug", ["east-branch-ma", "north-fork-wv"])
def test_a_record_named_only_a_bare_branch_name_needs_a_tie(resolver, waters, slug):
    st = slug[-2:].upper()
    assert resolver.needs_place_tie(S.norm_name(waters[slug]["name"]), st, slug)
    assert slug not in _slugs(resolver, _ev(waters[slug]["name"], st, town="Nowhereville"))
    if waters[slug].get("towns"):
        assert slug in _slugs(resolver, _ev(waters[slug]["name"], st, town=waters[slug]["towns"][0]))


def _branch_aliases(resolver):
    """[(state, alias, slugs)] of every whole-text alias that is a bare branch name, in every loaded waters file."""
    return sorted((st, an, list(slugs)) for (st, an), slugs in resolver.exact.items()
                  if st and S.GENERIC_BRANCH.fullmatch(an))


def test_the_branch_aliases_found(resolver):
    """The aliases the rule covers (2026-11-29): records in CA, IL, KS, MD, MN, OH, SD, VA, VT, WV and WY."""
    got = _branch_aliases(resolver)
    assert len(got) >= 20
    flat = {s for _, _, slugs in got for s in slugs}
    for s in ("north-branch-winooski-river-vt", "west-branch-herbert-run-md", "west-fork-mill-creek-oh",
              "west-fork-mill-creek-cincinnati-oh", "east-branch-jackson-river-va", "north-fork-little-muddy-creek-wy"):
        assert s in flat


def test_every_branch_alias_from_a_town_of_nowhere_is_unplaced(resolver):
    """Each bare branch alias, from a town no record of it lists and with no point: never placed by that alias."""
    aliases = _branch_aliases(resolver)
    assert len(aliases) >= 20
    for st, an, slugs in aliases:
        ev = _ev(an.title(), st, town="Nowhereville")
        got = _slugs(resolver, ev)
        assert not set(got) & set(slugs), (st, an, got)


def test_every_branch_alias_with_no_town_is_unplaced(resolver):
    aliases = _branch_aliases(resolver)
    assert len(aliases) >= 20
    for st, an, slugs in aliases:
        got = _slugs(resolver, _ev(an.title(), st))
        assert not set(got) & set(slugs), (st, an, got)


def test_every_branch_alias_from_its_records_own_town_is_placed(resolver, waters):
    """From a town only that record lists (among the alias's records), the alias still places the report there."""
    n = 0
    for st, an, slugs in _branch_aliases(resolver):
        for s in slugs:
            others = set().union(*[S.water_town_keys(waters[x].get("towns")) for x in slugs if x != s])
            own = [t for t in waters[s].get("towns") or [] if S.norm_town(t) not in others]
            if not own:
                continue
            got = _slugs(resolver, _ev(an.title(), st, town=own[0]))
            assert got == [s], (st, an, own[0], got)
            n += 1
    assert n >= 20


# --- the live cases -------------------------------------------------------------------------------------------------

def test_montpeliers_north_branch_stays_on_the_north_branch(resolver):
    """vt-dec's Montpelier reports that say only 'North Branch' (seven in the saved state of 2026-11-28)."""
    for text in ("North Branch", "North Branch River"):
        assert _slugs(resolver, _ev(text, "VT", town="Montpelier")) == ["north-branch-winooski-river-vt"]


@pytest.mark.parametrize("town", ["Brattleboro", "Burlington", None])
def test_a_north_branch_from_another_vermont_town_is_unplaced(resolver, town):
    pl = resolver.resolve(_ev("North Branch", "VT", town=town))
    assert "north-branch-winooski-river-vt" not in (pl.get("water_slugs") or [])
    assert pl["water_match"] == "none"


def test_catonsvilles_west_branch_stays_on_herbert_run(resolver):
    assert _slugs(resolver, _ev("West Branch", "MD", town="Catonsville")) == ["west-branch-herbert-run-md"]


@pytest.mark.parametrize("town", ["Hagerstown", "Cumberland"])
def test_a_west_branch_elsewhere_in_maryland_is_unplaced(resolver, town):
    assert "west-branch-herbert-run-md" not in _slugs(resolver, _ev("West Branch", "MD", town=town))


def test_a_west_fork_from_cincinnati_still_picks_by_town_or_stays_unplaced(resolver):
    """Two West Fork Mill Creek records both list Cincinnati: the town ties both, so the name stays ambiguous (never a
    guess between them); a Mount Healthy report picks the record that lists Mount Healthy."""
    assert _slugs(resolver, _ev("West Fork", "OH", town="Mount Healthy")) == ["west-fork-mill-creek-cincinnati-oh"]
    pl = resolver.resolve(_ev("West Fork", "OH", town="Columbus"))
    assert not pl.get("water_slugs")


def test_a_point_still_decides_as_before(resolver, waters):
    """The rule is for reports with no point: one on the North Branch in another town's field is judged by its point."""
    from shapely.geometry import Point
    b = waters["north-branch-winooski-river-vt"]["bbox"]
    g = S.water_geometry("north-branch-winooski-river-vt", waters)
    p = g.representative_point() if g is not None else Point((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    lat, lon = p.y, p.x
    assert "north-branch-winooski-river-vt" in _slugs(resolver, _ev("North Branch", "VT", town="Burlington",
                                                                    lat=lat, lon=lon))


def test_a_county_the_report_gives_is_a_tie(resolver, waters):
    """Minnesota (COUNTY_STATES): a report naming only 'West Branch' and a county the record reaches is placed there;
    a county neither West Branch record reaches leaves it unplaced."""
    slugs = resolver.exact[("MN", "west branch")]
    s = "west-branch-rum-river-mn"
    assert s in slugs
    other = set().union(*[S.record_counties("MN", waters[x]) for x in slugs if x != s])
    own = [(g, name) for g, name, _ in S.state_counties("MN") if g in S.record_counties("MN", waters[s]) and g not in other]
    assert own
    assert _slugs(resolver, _ev("West Branch", "MN", county=own[0][1])) == [s]
    far = next(name for g, name, _ in S.state_counties("MN")
               if not any(g in S.record_counties("MN", waters[x]) for x in slugs))
    assert not set(_slugs(resolver, _ev("West Branch", "MN", county=far))) & set(slugs)


# --- Massachusetts: Town River and West River ---------------------------------------------------------------------

@pytest.mark.parametrize("town", ["QUINCY", "Quincy", "BOSTON", None])
def test_a_town_river_from_another_town_is_unplaced(resolver, town):
    pl = resolver.resolve(_ev("Town River", "MA", town=town))
    assert "town-river-ma" not in (pl.get("water_slugs") or [])


@pytest.mark.parametrize("town", ["BRIDGEWATER", "West Bridgewater"])
def test_the_bridgewaters_town_river_is_still_placed(resolver, town):
    assert _slugs(resolver, _ev("Town River", "MA", town=town)) == ["town-river-ma"]


@pytest.mark.parametrize("town", ["WORCESTER", "SPRINGFIELD", None])
def test_a_west_river_from_another_town_is_unplaced(resolver, town):
    assert "west-river-ma" not in _slugs(resolver, _ev("West River", "MA", town=town))


@pytest.mark.parametrize("text", ["West River", "Unnamed tributary of the West River"])
def test_uptons_west_river_is_still_placed(resolver, text):
    """Upton's MassDEP report of 2026 names 'Unnamed tributary of the West River' (municipality UPTON)."""
    assert _slugs(resolver, _ev(text, "MA", town="UPTON")) == ["west-river-ma"]


@pytest.fixture(scope="module")
def cw():
    return M.load_crosswalk()


@pytest.fixture(scope="module")
def ma_waters():
    return M.load_waters()


@pytest.mark.parametrize("text,town,slug", [("TOWN RIVER", "BRIDGEWATER", "town-river-ma"),
                                            ("Town River", "WEST BRIDGEWATER", "town-river-ma"),
                                            ("WEST RIVER", "UPTON", "west-river-ma")])
def test_the_crosswalk_places_the_name_in_the_records_town(cw, ma_waters, text, town, slug):
    slugs, match, note = M.resolve_water([("portal", text)], town, None, cw, ma_waters)
    assert slugs == [slug] and match == "name" and note["via"] == "crosswalk on portal waterbody"


@pytest.mark.parametrize("text,town", [("TOWN RIVER", "QUINCY"), ("TOWN RIVER", None), ("Town River", "BROCKTON"),
                                       ("WEST RIVER", "WORCESTER"), ("WEST RIVER", None)])
def test_the_crosswalk_leaves_the_name_unplaced_in_another_town(cw, ma_waters, text, town):
    slugs, match, note = M.resolve_water([("portal", text)], town, None, cw, ma_waters)
    assert slugs == [] and match == "none" and note.get("no_slug")


def test_an_ingesters_crosswalk_placement_is_kept(resolver):
    """A MassDEP report the crosswalk placed by its town row keeps that water in the status resolver."""
    ev = _ev("TOWN RIVER", "MA", town="BRIDGEWATER")
    ev = {**ev, "water_slugs": ["town-river-ma"], "water_match": "name"}
    assert _slugs(resolver, ev) == ["town-river-ma"]


# --- review of 2026-11-29 (Astra): negation, county lists, the other callers of by_name ----------------------------

def test_a_negated_shared_name_still_takes_the_ingesters_water_off(resolver):
    """P2-1: negated_waters reads names without the town check. A no-point MA report the ingester put on the Town River,
    with no town, saying it did not reach the Town River, is placed on the Charles River it names, as on main."""
    ev = _ev("Did not reach Town River; sewage entered Charles River", "MA")
    ev = {**ev, "water_slugs": ["town-river-ma"], "water_match": "name"}
    assert "town-river-ma" in resolver.negated_waters(ev["waterbody_text"], "MA", ev)
    got = _slugs(resolver, ev)
    assert "town-river-ma" not in got and "charles-river-ma" in got


def test_an_operators_county_list_is_a_tie(resolver):
    """P2-2: the county step's reading of raw.counties (Missouri, KC Water) counts as the tie, as county_slugs reads it."""
    ev = _ev("East Branch", "MO")
    ev["raw"]["counties"] = ["Jackson County", "Clay County", "Platte County", "Cass County"]
    assert _slugs(resolver, ev) == ["east-branch-mo"]
    far = _ev("East Branch", "MO")
    far["raw"]["counties"] = ["Greene County"]
    assert "east-branch-mo" not in _slugs(resolver, far)


def _cso(oname, permit=None):
    return {**_ev("", "VT"), "waterbody_text": None, "event_type": "cso", "npdes_permit": permit, "outfall_name": oname}


def test_an_outfall_group_named_for_a_branch_is_tied_by_the_permits_registry_outfalls(resolver):
    """P3: by_registry reads the water an outfall group names ('North Branch CSOs: 009') through by_name. Montpelier's
    permit VT0100196 has registry outfall 009 on the North Branch and its discharger town is Montpelier: placed there,
    as on main."""
    assert _slugs(resolver, _cso("North Branch CSOs: 009", "VT0100196")) == ["north-branch-winooski-river-vt"]


@pytest.mark.parametrize("permit", ["VT0100013", "VT0100153"])
def test_an_outfall_group_branch_name_of_another_permit_is_not_the_north_branch(resolver, permit):
    """Another operator's group called 'North Branch' is not Montpelier's North Branch: main put these on it; now the
    report falls to the permit's own registry water."""
    assert "north-branch-winooski-river-vt" not in _slugs(resolver, _cso("North Branch CSOs: 001", permit))


def test_an_outfall_group_branch_name_with_no_permit_and_no_town_stays_unplaced(resolver):
    """Nothing in hand ties a bare 'North Branch' group to a record: no permit, no town, no point. Not placed (main
    placed it on the North Branch Winooski; no report of the saved state is of this shape)."""
    assert _slugs(resolver, _cso("North Branch CSOs: 001")) == []


def test_a_permits_registry_outfalls_elsewhere_are_no_tie(resolver):
    """A permit whose registry outfalls lie far from the North Branch does not tie a bare 'North Branch' to it."""
    ev = {**_ev("North Branch", "VT"), "npdes_permit": "VT0100153"}      # Burlington Main
    assert "north-branch-winooski-river-vt" not in _slugs(resolver, ev)


def test_report_named_rivers_recognises_a_generic_name_without_a_tie(resolver):
    """report_named_rivers says whether the report itself named the river it is placed on: recognition, not placement."""
    ev = _ev("North Branch", "VT")
    assert "north-branch-winooski-river-vt" in S.report_named_rivers(ev, resolver)
