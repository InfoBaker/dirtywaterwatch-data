"""CIWQS placement uses source destinations and labelled geometric determinations."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from build import status as S
from common import event
from ingest import ca_swrcb_ciwqs_spills as C
from ingest import ca_swrcb_ciwqs_sso_2006 as H


REVIEW = json.loads((Path(__file__).parent / "fixtures/ca_ciwqs_review.json").read_text())


@pytest.mark.parametrize("row", REVIEW["reread_history"], ids=lambda row: row["spill_id"])
def test_saved_denials_and_watershed_labels_are_not_receiving_waters(row, resolver):
    # Use both the source parser and saved-record retention path.
    reverse = {v: k for k, v in H.COLUMNS.items()}
    headers = list(dict.fromkeys([*H.REQUIRED, *(reverse.get(k, k) for k in row)]))
    source = {reverse.get(k, k): v for k, v in row.items()}
    parsed = H.read_file("\t".join(headers) + "\n" +
                         "\t".join(source.get(k, "") for k in headers) + "\n")
    saved, _ = H.build(parsed, "2026-11-28T20:39:34Z", [], wdids={}, names={})
    repeated, _ = H.build(parsed, "2026-11-29T20:39:34Z", saved, wdids={}, names={})
    assert repeated[0]["event_id"] == saved[0]["event_id"]
    before = deepcopy(repeated[0])
    r = S.Resolver(S.load_waters(), [], {}, {}, {})
    assert r.resolve(repeated[0])["water_slugs"] == []
    assert repeated[0] == before


@pytest.mark.parametrize("text,expected", [
    ("The major watershed is Test Creek.", []),
    ("Watershed Boundaries - Test Creek", []),
    ("Test Creek Watershed", []),
    ("Spill did not reach surface water. Test Creek is nearby.", []),
    ("Spill entered a drain, which flows to Test Creek.", []),
    ("If sewage reaches Test Creek, sampling is done weekly.", []),
    ("Sampling is done weekly in Test Creek.", []),
    ("Spill never reached Test Creek. Sewage entered Other Creek.", ["other-creek-ca"]),
    ("No impacts were observed elsewhere. Sewage entered Test Creek.", ["test-creek-ca"]),
    ("Sewage entered Test Creek in May.", ["test-creek-ca"]),
    ("The major watershed is Other Creek. Sewage entered Test Creek.", ["test-creek-ca"]),
    ("No equipment failed, but sewage entered Test Creek.", ["test-creek-ca"]),
    ("No equipment failed and sewage entered Test Creek.", ["test-creek-ca"]),
    ("Sewage was not recovered and entered Test Creek.", ["test-creek-ca"]),
    ("Sewage entered Test Creek and did not reach Other Creek.", ["test-creek-ca"]),
    ("The storm drain flows into Test Creek.", []),
    ("The storm drain flowed into Test Creek.", []),
    ("Spill entered a drain, which flowed into Test Creek.", []),
    ("Test Creek was impacted by sewage.", ["test-creek-ca"]),
    ("No sewage entered Test Creek.", []),
    ("Sewage entered Test Creek. Sampling in Other Creek is done weekly.", ["test-creek-ca"]),
    ("Sewage is discharging into Test Creek.", ["test-creek-ca"]),
    ("No equipment failed when sewage entered Test Creek.", ["test-creek-ca"]),
    ("Test Creek, Uncataloged Creek, Other Creek", ["other-creek-ca", "test-creek-ca"]),
    ("Test Creek, Uncataloged Creek, and Other Creek", ["other-creek-ca", "test-creek-ca"]),
])
def test_historical_narrative_evidence_is_local(text, expected, resolver):
    e = spill(source_id=H.SOURCE_ID, waterbody_text=None, lat=38.009,
              raw={"state": "CA", "spill_category": "1", "reached_water": True,
                   "SURFACE WATER IMPACT": text,
                   "destination_points": [{"lat": 38.1, "lon": -122.05}]})
    assert resolver.resolve(e)["water_slugs"] == expected


def test_affirmative_ocean_arrival_is_preserved(resolver):
    r = S.Resolver({"pacific-ocean-ca": {"slug": "pacific-ocean-ca", "name": "Pacific Ocean",
                                         "state": "CA", "kind": "ocean"}}, [], {}, {}, {})
    e = spill(source_id=H.SOURCE_ID, waterbody_text=None,
              raw={"state": "CA", "spill_category": "1", "reached_water": True,
                   "SURFACE WATER IMPACT": "Sewage entered the Pacific Ocean."})
    assert r.resolve(e)["water_slugs"] == ["pacific-ocean-ca"]


@pytest.mark.parametrize("row", REVIEW["history"], ids=lambda row: row["spill_id"])
def test_saved_historical_receiving_narratives_prevent_unrelated_placement(row, resolver):
    records, _ = H.build([row], "2026-11-28T20:39:34Z", [], wdids={}, names={})
    repeated, _ = H.build([row], "2026-11-29T20:39:34Z", records, wdids={}, names={})
    e = repeated[0]
    assert e["event_id"] == records[0]["event_id"] == H.SOURCE_ID + ":" + row["spill_id"]
    before = deepcopy(e)
    r = S.Resolver(S.load_waters(), [], {}, {}, {})
    p = r.resolve(e)
    allowed = {"888095": {"Pinole Creek"}, "887555": {"Sausal Creek"},
               "888357": {"Lion Creek", "Arroyo Viejo", "Arroyo Viejo Creek", "Damon Slough"}}
    assert {r.waters[s]["name"] for s in p["water_slugs"]} <= allowed[row["spill_id"]]
    assert "source names no water" not in p.get("note", "")
    assert e == before


def test_destination_does_not_restore_a_negated_namesake(resolver):
    waters = {w["slug"]: w for w in [water("origin-test", "Test Creek", 38.1),
                                     water("destination-test", "Test Creek", 38),
                                     water("other", "Other Creek", 38)]}
    r = S.Resolver(waters, [], {}, {}, {})
    e = spill(waterbody_text="Sewage entered Other Creek; did not reach Test Creek")
    assert r.resolve(e)["water_slugs"] == ["other"]


@pytest.mark.parametrize("field", ["FINAL SPILL DEST EXPL", "SURFACE WATER IMPACT", "BEACH IMPACT"])
def test_historical_narrative_names_override_origin_geometry(field, resolver):
    e = spill(source_id=H.SOURCE_ID, waterbody_text=None,
              raw={"state": "CA", "spill_category": "1", "reached_water": True,
                   field: "Spill entered Test Creek"})
    p = resolver.resolve(e)
    assert p["water_slugs"] == []  # Named water is too far away; origin lies on Other Creek.
    e["lat"] = 38.009
    assert resolver.resolve(e)["water_slugs"] == ["test-creek-ca"]


@pytest.mark.parametrize("text", ["Absent Creek", "An unnamed drainage", "Test Creek Watershed"])
def test_unresolved_historical_narrative_does_not_enable_nearest_water(text, resolver):
    e = spill(source_id=H.SOURCE_ID, waterbody_text=None, lat=38.009,
              raw={"state": "CA", "spill_category": "1", "reached_water": True,
                   "SURFACE WATER IMPACT": text})
    assert resolver.resolve(e)["water_slugs"] == []


@pytest.mark.parametrize("text", ["", " ", "NA", "N/A"])
def test_empty_historical_narrative_placeholders_allow_bounded_inference(text, resolver):
    e = spill(source_id=H.SOURCE_ID, waterbody_text=None, lat=38.009,
              raw={"state": "CA", "spill_category": "1", "reached_water": True,
                   "SURFACE WATER IMPACT": text})
    assert resolver.resolve(e)["water_slugs"] == ["test-creek-ca"]


def test_saved_singular_carquinez_spelling_keeps_identity_and_wording(resolver):
    rows = REVIEW["current"]
    records, _ = C.build(rows, "2026-11-28T20:37:30Z", [], {})
    repeated, _ = C.build(rows, "2026-11-29T20:37:30Z", records, {})
    e = repeated[0]
    assert e["event_id"] == records[0]["event_id"] == C.SOURCE_ID + ":891786"
    assert e["waterbody_text"] == "Carquinez Straight"
    assert e["raw"]["receiving_water"] == "Carquinez Straight"
    before = deepcopy(e)
    waters = S.load_waters()
    # The saved deployment outline makes this test independent of an optional OBL checkout.
    waters["carquinez-strait-ca"].update(REVIEW["carquinez_outline"])
    p = S.Resolver(waters, [], {}, {}, {}).resolve(e)
    assert p["water_slugs"] == ["carquinez-strait-ca"]
    assert p["ciwqs_placement"]["matches"][0]["distance_m"] == 0
    assert e == before


def water(slug, name, lat, state="CA"):
    return {"slug": slug, "name": name, "state": state, "kind": "stream",
            "bbox": [-122.1, lat, -122.0, lat], "towns": [],
            "geometry": {"type": "LineString", "coordinates": [[-122.1, lat], [-122.0, lat]]}}


@pytest.fixture
def resolver():
    S._GEOM_CACHE.clear()
    waters = {w["slug"]: w for w in [water("test-creek-ca", "Test Creek", 38),
                                     water("other-creek-ca", "Other Creek", 38.1)]}
    yield S.Resolver(waters, [], {}, {}, {})
    S._GEOM_CACHE.clear()


def spill(**kw):
    values = dict(source_id=C.SOURCE_ID, source_record_id="test", event_type="sso",
                  waterbody_text="Test Creek", lat=38.1, lon=-122.05, coord_source="source",
                  raw={"state": "CA", "spill_category": "1", "reached_water": True,
                       "destination_points": [{"lat": 38, "lon": -122.05}]})
    return event(**{**values, **kw})


def test_destination_places_named_water_instead_of_water_at_origin(resolver):
    e = spill()
    before = deepcopy(e)
    p = resolver.resolve(e)
    assert p["water_slugs"] == ["test-creek-ca"]
    assert p["water_match"] == "name"
    assert p["ciwqs_placement"]["point_basis"] == "source destination 1"
    assert "destination" in p["note"]
    assert e == before


def test_unmatched_named_water_never_falls_back_to_a_different_nearby_water(resolver):
    p = resolver.resolve(spill(waterbody_text="Absent Creek"))
    assert p["water_slugs"] == []
    assert p["ciwqs_placement"]["unmatched_reason"] == "no such water in our records"


def test_historical_nearest_water_is_bounded_and_labelled_ours(resolver):
    e = spill(source_id="ca-swrcb-ciwqs-sso-2006-order", waterbody_text=None, lat=38.009,
              raw={"state": "CA", "spill_category": "1", "reached_water": True})
    p = resolver.resolve(e)
    assert p["water_slugs"] == ["test-creek-ca"]
    assert p["water_match"] == "inferred"
    assert p["ciwqs_placement"]["method"] == "nearest mapped water within 2000 m"
    assert "We" in p["note"] and "flow path" in p["note"]
    assert 900 < p["ciwqs_placement"]["distance_m"] < 1100
    assert resolver.resolve({**e, "lat": 38.05})["water_slugs"] == []


def test_equally_near_historical_waters_are_ambiguous(resolver):
    resolver.waters["close-creek-ca"] = water("close-creek-ca", "Close Creek", 38.018)
    e = spill(source_id="ca-swrcb-ciwqs-sso-2006-order", waterbody_text=None, lat=38.009,
              raw={"state": "CA", "spill_category": "1", "reached_water": True})
    p = resolver.resolve(e)
    assert not p["water_slugs"]
    assert p["ciwqs_placement"]["unmatched_reason"] == "ambiguous"


def test_non_water_categories_and_explicit_denial_are_not_placed(resolver):
    for e in (spill(raw={"state": "CA", "spill_category": "2", "reached_water": False}),
              spill(waterbody_text="Did not reach receiving water")):
        assert not resolver.resolve(e)["water_slugs"]


def test_other_sources_keep_their_existing_placement(resolver):
    assert resolver.resolve(spill(source_id="other-source", waterbody_text=None))["water_slugs"] == ["other-creek-ca"]


def test_destination_does_not_pick_a_namesake_far_from_every_source_point(resolver):
    e = spill(lat=37, raw={"state": "CA", "spill_category": "1", "reached_water": True,
                          "destination_points": [{"lat": 37.01, "lon": -122.05}]})
    assert not resolver.resolve(e)["water_slugs"]


def test_destination_disambiguates_the_same_name_at_the_origin(resolver):
    resolver = S.Resolver({"one": water("one", "Test Creek", 38),
                           "two": water("two", "Test Creek", 38.1)}, [], {}, {}, {})
    assert resolver.resolve(spill())["water_slugs"] == ["one"]


def test_missing_outline_cannot_waive_the_named_water_point_guard(resolver):
    resolver = S.Resolver({"no-outline": {"slug": "no-outline", "name": "Test Creek", "state": "CA"}}, [], {}, {}, {})
    assert resolver.resolve(spill())["water_slugs"] == []


def test_named_water_catalog_extent_can_identify_the_place_without_an_outline(resolver):
    w = water("extent-only", "Test Creek", 38)
    w.pop("geometry")
    r = S.Resolver({w["slug"]: w}, [], {}, {}, {})
    p = r.resolve(spill())
    assert p["water_slugs"] == ["extent-only"]
    assert p["ciwqs_placement"]["matches"][0]["check_basis"] == "catalog bounding box"
    assert p["ciwqs_placement"]["matches"][0]["distance_m"] is None


def test_midnight_is_still_a_source_minute_and_fields_survive_repeat_reads():
    row = {"spill_event_id": "test", "version": "1", "spill_type": "Category 1",
           "start_at": "11/01/2026 00:00", "end_at": "", "causes": "Root blockage",
           "receiving_water": "Test Creek", "volume_total_gal": "1200", "wdid": "2SSO99001"}
    a = C.build([row], "2026-11-28T20:00:00Z", [], {})[0][0]
    b = C.build([row], "2026-11-29T20:00:00Z", [a], {})[0][0]
    assert a["event_id"] == b["event_id"]
    assert a["time_precision"] == "minute"
    assert a["started_at"] == "2026-11-01T00:00:00-07:00"
    assert a["ended_at"] is None and a["volume_gal"] == 1200
    assert a["raw"]["causes"] == "Root blockage" and a["waterbody_text"] == "Test Creek"


@pytest.mark.parametrize("reader,original,revision", [
    (C, REVIEW["current"][0], {"version": "2.0"}),
    (H, REVIEW["history"][0], {"certified_on": "11/28/2026"}),
])
def test_saved_source_revision_survives_later_read_of_older_row(reader, original, revision):
    first, _ = reader.build([original], "2026-11-28T20:40:00Z", [], wdids={})
    corrected = {**original, **revision, "end_at": "", "volume_total_gal": "42"}
    second, _ = reader.build([corrected], "2026-11-29T20:40:00Z", first, wdids={})
    assert second[0]["ended_at"] is None and second[0]["volume_gal"] == 42
    third, _ = reader.build([original], "2026-11-30T20:40:00Z", second, wdids={})
    absent, _ = reader.build([], "2026-12-01T20:40:00Z", third, wdids={})
    for records in (third, absent):
        assert records[0]["event_id"] == first[0]["event_id"]
        assert records[0]["ended_at"] is None
        assert records[0]["volume_gal"] == 42
        assert records[0]["source_updated_at"] == second[0]["source_updated_at"]


@pytest.mark.parametrize("reader,original", [(C, REVIEW["current"][0]), (H, REVIEW["history"][0])])
def test_older_file_cannot_restore_a_corrected_value_at_the_same_row_version(reader, original):
    first, _ = reader.build([original], "2026-11-28T20:40:00Z", [], wdids={},
                            file_modified="2026-11-28T18:00:00+00:00")
    corrected = {**original, "end_at": "", "volume_total_gal": "42"}
    second, _ = reader.build([corrected], "2026-11-29T20:40:00Z", first, wdids={},
                             file_modified="2026-11-29T18:00:00+00:00")
    third, _ = reader.build([original], "2026-11-30T20:40:00Z", second, wdids={},
                            file_modified="2026-11-28T18:00:00+00:00")
    assert third[0]["event_id"] == second[0]["event_id"]
    assert third[0]["ended_at"] is None and third[0]["volume_gal"] == 42
    assert third[0]["fetched_at"] == second[0]["fetched_at"]


def test_live_report_names_have_their_own_local_water_records(monkeypatch):
    """Minimal public points/names only; no contacts, narratives or street addresses."""
    S._GEOM_CACHE.clear()
    waters = S.load_waters()
    # Optional OBL outlines are supplied by the deployment; check new inline NHD
    # records everywhere, and the alias/destination cases when outlines are present.
    available = {s for s in waters if S.water_geometry(s, waters) is not None}
    r = S.Resolver(waters, [], {}, {}, {})
    rows = json.loads((Path(__file__).parent / "fixtures/ca_ciwqs_placement.json").read_text())
    for row in rows:
        if row["waterbody_text"] in {"Carquinez Straights", "Lake Don Pedro", "Newport Harbor"}:
            expected = {"Carquinez Straights": "carquinez-strait-ca", "Lake Don Pedro": "don-pedro-reservoir-ca", "Newport Harbor": "newport-bay-ca"}[row["waterbody_text"]]
            assert row["waterbody_text"] in waters[expected]["aliases"]
            if expected not in available:
                continue
        p = r.resolve(event(**row))
        assert p["water_slugs"], (row["source_record_id"], row["waterbody_text"], p)
        assert p["water_match"] == "name"
    S._GEOM_CACHE.clear()


def test_date_only_start_and_timed_end_keep_separate_precision():
    row = {"spill_event_id": "test-date", "version": "1", "spill_type": "Category 1",
           "start_at": "11/01/2026", "end_at": "11/02/2026 00:00", "wdid": "2SSO99001"}
    a = C.build([row], "2026-11-28T20:00:00Z", [], {})[0][0]
    assert a["time_precision"] == "day"
    assert a["raw"]["ended_at_precision"] == "minute"
    assert S.end_precision(a) == "minute"


def test_raw_contact_keys_are_declared_without_default_redaction():
    import yaml
    from common import DATA_DIR
    for sid, keys in [(C.SOURCE_ID, {"CERTIFIED_BY", "CERTIFIER_TITLE"}),
                      ("ca-swrcb-ciwqs-sso-2006-order", {"CERT PERSON NAME", "CERT PERSON TITLE", "CERT LOCATION", "CERT ID", "SSO OPERATOR NAME", "SSO OPERATOR PHONE"})]:
        config = yaml.safe_load((DATA_DIR / "sources" / (sid + ".yaml")).read_text())
        assert keys <= set(config["raw_fields"]["reporter_contact"])
        assert config["raw_fields"]["customer_identifier"] == []


def test_county_map_uses_present_named_channels_not_past_or_watershed_polygons():
    import sys
    from common import ROOT
    sys.path.insert(0, str(ROOT / "scripts"))
    from ca_ciwqs_water_records import county_features
    placemark = '''<Placemark><ExtendedData><SchemaData>
      <SimpleData name="NAME">Example Creek</SimpleData><SimpleData name="LTYPE">Creek</SimpleData>
      </SchemaData></ExtendedData><Polygon><outerBoundaryIs><LinearRing><coordinates>
      -122.1,38,0 -122,38,0 -122,38.01,0 -122.1,38,0
      </coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>'''
    xml = '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
    for era in ['PRESENT', 'PAST']:
        xml += '<Folder><name>' + era + '</name><Folder><name>Creek</name>' + placemark + '</Folder></Folder>'
    xml += '<Folder><name>Watersheds</name>' + placemark + '</Folder></Document></kml>'
    rows = county_features(xml)
    assert list(rows) == ['Example Creek']
    assert len(rows['Example Creek']) == 1


def test_nearest_water_miss_is_rechecked_when_a_water_record_is_added():
    from build.placement_cache import Dependencies, digest
    e = spill(source_id="ca-swrcb-ciwqs-sso-2006-order", waterbody_text=None, lat=38.03,
              raw={"state": "CA", "spill_category": "1", "reached_water": True})
    waters = {"old": water("old", "Old Creek", 38)}
    first = Dependencies(S.Resolver(waters, [], {}, {}, {}), {s: digest(w) for s, w in waters.items()})
    p, group = first.resolve(e)
    assert not p["water_slugs"]
    waters["new"] = water("new", "New Creek", 38.02)
    second = Dependencies(S.Resolver(waters, [], {}, {}, {}), {s: digest(w) for s, w in waters.items()}, first.saved())
    assert not second.valid(group)
    assert second.resolve(e)[0]["water_slugs"] == ["new"]


def test_placement_keeps_explicit_caloes_link_and_public_determination(resolver):
    from ingest import ca_caloes as O
    from export import build as E
    from build.redact import redactor_for
    e = spill(source_id="ca-swrcb-ciwqs-sso-2006-order", waterbody_text=None, lat=38.009,
              raw={"state": "CA", "spill_category": "1", "reached_water": True, "caloes_control_number": "24-0123"})
    oes = event(source_id=O.SOURCE_ID, source_record_id="24-0123", event_type="sso", raw={"state": "CA"})
    O.link_ciwqs([oes], [e])
    assert oes["duplicate_of"] == e["event_id"]
    p = resolver.resolve(e)
    public = E.public_record(e, p, redactor_for([e]))
    assert public["lat"] == e["lat"] and public["waterbody_text"] is None
    assert "our geographic determination" in public["placement_note"]
    assert oes["duplicate_of"] == e["event_id"]
