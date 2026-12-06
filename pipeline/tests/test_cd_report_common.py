"""Shared pieces of the consent-decree report readers (ingest/cd_report_common.py): placement inside the operator's
area, the placement cache, text cleaning and clock changes."""
from zoneinfo import ZoneInfo

from ingest import cd_report_common as C

BOX = (-84.36, 33.60, -84.02, 33.98)        # DeKalb County
LINE_IN = {"type": "MultiLineString", "coordinates": [[[-84.28, 33.70], [-84.26, 33.72]]]}
LINE_OUT = {"type": "MultiLineString", "coordinates": [[[-85.10, 34.50], [-85.00, 34.60]]]}
RECORDS = [
    {"slug": "shoal-creek-candler-mcafee-ga", "name": "Shoal Creek", "geometry": LINE_IN},
    {"slug": "shoal-creek-ga", "name": "Shoal Creek", "geometry": LINE_OUT},
    {"slug": "sugar-creek-a-ga", "name": "Sugar Creek", "geometry": LINE_IN, "gnis_id": "1"},
    {"slug": "sugar-creek-b-ga", "name": "Sugar Creek", "geometry": LINE_IN, "gnis_id": "2"},
    {"slug": "south-river-ga", "name": "South River", "bbox": [-84.42, 33.36, -83.86, 33.71]},
    {"slug": "south-river-rest-ga", "name": "South River", "bbox": [-84.30, 33.50, -84.10, 33.65],
     "covers_part_of": "south-river-ga"},
    {"slug": "cobbs-creek-ga", "name": "Cobbs Creek", "aliases": ["Cobb Creek"], "geometry": LINE_IN},
]


def test_a_name_is_placed_only_on_a_record_reaching_the_area():
    w = C.AreaWaters(RECORDS, BOX)
    assert w.match("Shoal Creek") == (["shoal-creek-candler-mcafee-ga"], "the record of that name in the area")
    assert w.match("shoal creek")[0] == ["shoal-creek-candler-mcafee-ga"]
    assert w.match("Sugar Creek") == ([], "2 records of that name in the area")       # two unrelated records
    assert sorted(w.match("South River")[0]) == ["south-river-ga", "south-river-rest-ga"]  # one river's parts
    assert w.match("Cobb Creek")[0] == ["cobbs-creek-ga"]                                # an alias
    assert w.match("Town Creek") == ([], "no record of that name in the area")


def test_place_on_area_lists_what_it_cannot_place():
    w = C.AreaWaters(RECORDS, BOX)
    got = C.place_on_area(["West Tributary", "Shoal Creek"], w, "DeKalb County", True)
    assert got["water_slugs"] == ["shoal-creek-candler-mcafee-ga"] and got["water_match"] == "inferred"
    assert got["raw"]["_placement"] == "named_water_only" and "Shoal Creek" in got["raw"]["_place_basis"]
    got = C.place_on_area(["Sugar Creek"], w, "DeKalb County", True)
    assert got["water_slugs"] == [] and got["raw"]["_placement"] == "listed_only"
    assert "several of our water records there share" in got["raw"]["_placement_reason"]
    got = C.place_on_area(["Town Creek"], w, "DeKalb County", True)
    assert "we hold no record of that water there" in got["raw"]["_placement_reason"]
    # a report that reached no water is never listed as unplaced: the build counts it as reaching no water
    assert C.place_on_area(["Town Creek"], w, "DeKalb County", False)["raw"] == {"_placement": "named_water_only"}
    assert C.place_on_area([], w, "DeKalb County", True)["raw"] == {"_placement": "named_water_only"}


def test_placement_cache_loads_the_records_weekly_or_for_a_new_name():
    loads = []

    def load():
        loads.append(1)
        return C.AreaWaters(RECORDS, BOX)
    state = {}
    got = C.placement_cache(state, {"Shoal Creek"}, load, 1, "2026-11-29T00:00:00Z")
    assert got["Shoal Creek"]["slugs"] == ["shoal-creek-candler-mcafee-ga"] and len(loads) == 1
    C.placement_cache(state, {"Shoal Creek"}, load, 1, "2026-11-30T00:00:00Z")
    assert len(loads) == 1                                                  # cached
    C.placement_cache(state, {"Shoal Creek", "South River"}, load, 1, "2026-11-30T00:00:00Z")
    assert len(loads) == 2 and "South River" in state["placement_cache"]["names"]   # a new name
    C.placement_cache(state, {"Shoal Creek"}, load, 1, "2026-12-08T00:00:00Z")
    assert len(loads) == 3                                                  # a week on
    C.placement_cache(state, {"Shoal Creek"}, load, 2, "2026-12-08T01:00:00Z")
    assert len(loads) == 4                                                  # a new placement version
    cached = C.CachedWaters(state["placement_cache"]["names"])
    assert cached.match("Shoal Creek")[0] == ["shoal-creek-candler-mcafee-ga"]


def test_clean_joins_words_broken_over_lines_only():
    assert C.clean("Ground Surface (defec- tive pipe under- ground)") == "Ground Surface (defective pipe underground)"
    assert C.clean("SSO On-\ngoing") == "SSO Ongoing"
    assert C.clean("Munici- pal") == "Municipal"
    assert C.clean("Non-Capacity  RGSHO2") == "Non-Capacity RGSHO2"     # a hyphen before a capital stays


def test_local_instant_refuses_the_hours_a_clock_change_skips_or_repeats():
    tz = ZoneInfo("America/Chicago")
    assert C.local_instant(2026, 3, 8, 2, 30, tz) is None
    assert C.local_instant(2026, 11, 1, 1, 30, tz) is None
    assert C.local_instant(2026, 7, 1, 16, 13, tz).isoformat() == "2026-07-01T16:13:00-05:00"


def test_placement_text_says_we_and_our_once():
    """Finding 9: public placement text speaks as "we" and "our" (docs/editors-guide.md), each thing said once."""
    w = C.AreaWaters(RECORDS, BOX)
    texts = [C.place_on_area(["Shoal Creek"], w, "DeKalb County", True)["raw"]["_place_basis"],
             C.place_on_area(["Sugar Creek"], w, "DeKalb County", True)["raw"]["_placement_reason"],
             C.place_on_area(["Town Creek"], w, "DeKalb County", True)["raw"]["_placement_reason"]]
    for t in texts:
        assert "this site" not in t and "the site" not in t and ("we " in t or "our " in t)
        assert t.count("by name") <= 1 and t.count("no record") <= 1
    assert texts[0] == "Shoal Creek: we matched the name to our record of that water in DeKalb County"


def test_earliest_instant_of_a_wall_clock_time():
    """Finding 4: the earliest instant a reported wall-clock time can be: itself, the first of a repeated time, the
    clock change itself for a time the change skips."""
    from datetime import UTC, datetime
    tz = ZoneInfo("America/New_York")
    assert C.earliest_instant(2026, 3, 8, 2, 30, tz) == datetime(2026, 3, 8, 7, 0, tzinfo=UTC)
    assert C.earliest_instant(2026, 11, 1, 1, 30, tz) == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    assert C.earliest_instant(2026, 7, 1, 16, 13, tz) == datetime(2026, 7, 1, 20, 13, tzinfo=UTC)
