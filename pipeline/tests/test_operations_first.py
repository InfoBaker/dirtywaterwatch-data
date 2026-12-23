"""The first three feeding-operation readers (Iowa DNR, California CIWQS, Montana DEQ) and the record check, on real
rows of each source (fixtures/operations/; contact fields, and the one row the agency marks not for public view,
replaced by invented values) and on synthetic records in two shapes later readers need (one agency id with several
sites; a feature point with a receiving water). Expected mappings are written out here, never read from the readers'
own tables.
Run from pipeline/: python -m pytest tests/test_operations_first.py -q
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from operations import base, ca_ciwqs_cafo as CA, ia_dnr_afo as IA, mt_deq_cafo as MT
from operations.schema import (FAMILIES, KEYS, POINT_BASIS, STATE_BOX, OperationError, as_written, check_operation,
                               family_of, in_box, operation)

FIX = Path(__file__).parent / "fixtures" / "operations"
AT = "2026-12-22T07:41:00Z"
IA_ROWS = json.loads((FIX / "ia-afo-rows.json").read_text())
MT_ROWS = json.loads((FIX / "mt-cafo-rows.json").read_text())
CA_BYTES = (FIX / "ca-cafo.csv").read_bytes()
CA_ROWS = base.csv_rows(CA_BYTES)
SHAPES = json.loads((FIX / "synthetic-shapes.json").read_text())
DUMMIES = ("example.staff", "dummy comment", "Example Operator", "Example Permittee", "Example title", "Example measure",
           "Example Road", "Exampleville", "59000")


def ia(rows=IA_ROWS):
    recs, dropped, notes, withheld = IA.build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def ca(rows=CA_ROWS):
    recs, dropped, notes, withheld = CA.build(copy.deepcopy(rows), AT, "2026-12-16T00:55:21.305199")
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def mt(rows=MT_ROWS):
    recs, dropped, notes, withheld = MT.build(copy.deepcopy(rows), AT, "2026-12-22T03:04:49Z")
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def row_of(rows, key, field):
    return next(a for a in rows if str(a[field]) == key)


def with_row(rows, key, field, **change):
    return [dict(a, **change) if str(a[field]) == key else a for a in rows]


def without_column(rows, col):
    return [{k: v for k, v in a.items() if k != col} for a in rows]


# ------------------------------------------------------------------ Iowa

def test_iowa_reads_every_row_with_what_is_left_out_counted():
    recs, dropped, notes, withheld = ia()
    assert len(IA_ROWS) == 20 and len(recs) == 16
    assert dropped == {"not for public view": 1, "truck wash": 1, "rows of one facility id that disagree": 2}
    assert withheld == ["71955"]
    assert notes == {"points that are not coordinates": 1, "reference words outside the table": 1}


IA_STATUS = {"61264": ("Active", "in_force"), "61163": ("Active", "in_force"), "66118": ("Active", "in_force"),
             "65836": ("Inactive", "not_in_force"), "59421": ("Inactive", "not_in_force"),
             "60093": ("Inactive", "not_in_force"), "63972": ("Inactive", "not_in_force"),
             "68585": ("Active", "in_force")}


@pytest.mark.parametrize("key", sorted(IA_STATUS))
def test_iowa_every_status_word_maps_as_written_out_here(key):
    r = ia()[0][key]
    assert (r["status_as_written"], r["norm"]["status"]) == IA_STATUS[key]


def test_iowa_text_is_the_sources_own():
    recs = ia()[0]
    for key, r in recs.items():
        a = row_of(IA_ROWS, key, "progid")
        assert r["name_as_written"] == as_written(a["facName"])
        assert r["address_as_written"] == as_written(a["LocAddress"]) and r["address_basis"] == "location"
        assert r["town_as_written"] == as_written(a["CityName"]) and r["county_as_written"] == as_written(a["countyName"])
        assert r["type_as_written"] == a["OperatType"] and r["record_url"] == a["Hyperlink"]
        assert r["animal_units_as_written"] == a["AnimalUnit"]


@pytest.mark.parametrize("key,basis", [
    ("61264", "not_stated"),        # refPntTxt blank, colMthTxt blank
    ("61163", "entrance"),          # PLANT ENTRANCE (GENERAL)
    ("66118", "site"),              # CENTER OF FACILITY
    ("66011", "not_stated"),        # STORAGE TANK: a word outside the table, kept as written
    ("60093", "address_match"),     # ADDRESS MATCHING-DIGITIZED
    ("59421", "section"),           # PUBLIC LAND SURVEY - SIXTEENTH SECTION
    ("68585", "none"),              # latitude and longitude exchanged: no point
])
def test_iowa_point_basis_follows_dnrs_own_words(key, basis):
    r, a = ia()[0][key], row_of(IA_ROWS, key, "progid")
    assert r["point_basis"] == basis
    assert r["point_words"] == as_written(a["refPntTxt"])
    if basis != "none":
        assert (r["lat"], r["lon"]) == (a["Latitude"], a["Longitude"])
    else:
        assert r["lat"] is None and r["point_not_a_coordinate"] is True


def test_iowa_a_reference_word_outside_the_table_is_not_stated_kept_and_counted():
    recs, _, notes, _ = ia(with_row(IA_ROWS, "66118", "progid", refPntTxt="UNKNOWN", colMthTxt=None))
    assert recs["66118"]["point_basis"] == "not_stated" and recs["66118"]["point_words"] == "UNKNOWN"
    assert notes["reference words outside the table"] == 2
    recs, _, _, _ = ia(with_row(IA_ROWS, "66118", "progid", colMthTxt="ADDRESS MATCHING-SOMETHING NEW"))
    assert recs["66118"]["point_basis"] == "site"      # a method outside the table decides nothing


def test_iowa_family_rule_one_kind_two_kinds_none_and_other():
    recs = ia()[0]
    assert recs["61264"]["norm"]["family"] == "poultry"                 # Chickens only
    assert recs["66118"]["norm"]["family"] == "swine"
    assert recs["66480"]["norm"]["family"] == "cattle"
    assert recs["66357"]["norm"]["family"] == "mixed"                   # two families above zero
    assert recs["69078"]["norm"]["family"] == "not_stated"              # no head count
    assert recs["61182"]["norm"]["family"] == "other"
    assert recs["61264"]["animals_as_written"] == [{"label": "Head", "kind": "Chickens", "count": 1700000}]


def test_iowa_truck_washes_are_dropped_and_confinements_with_a_digester_or_wash_kept():
    recs, dropped, _, _ = ia()
    assert "65062" not in recs and dropped["truck wash"] == 1
    assert recs["60218"]["type_as_written"] == "Confinement/Digester"
    assert recs["65115"]["type_as_written"] == "Confinement/Livestock Truck Wash"
    assert IA.drop_reason("Livestock Truck Wash/Digester") == "digester and truck wash"
    with pytest.raises(base.UnknownWord):
        IA.drop_reason("Confinement/Hatchery")


# each fixture row's permit flags in DNR's words, written out here: Y an entry, N none
IA_PERMITS = {"61264": ["Construction permit"], "61163": ["Construction permit", "NPDES permit"], "66118":
              ["Construction permit"], "69078": ["NPDES permit"], "61182":
              ["Construction permit"], "60218": ["Construction permit"], "66357": [], "66480": [], "66011": []}


@pytest.mark.parametrize("key", sorted(IA_PERMITS))
def test_iowa_a_permit_flag_of_y_is_the_permit_in_dnrs_words(key):
    r = ia()[0][key]
    assert r["permits"] == [{"number": None, "kind_as_written": k} for k in IA_PERMITS[key]]
    assert not any(":" in p["kind_as_written"] for p in r["permits"])          # never a column code


@pytest.mark.parametrize("cons,npdes,kinds", [("Y", "N", ["Construction permit"]), ("N", "Y", ["NPDES permit"]),
                                              ("Y", "Y", ["Construction permit", "NPDES permit"]), ("N", "N", []),
                                              (None, "", []), ("", None, []), ("Y ", "N", ["Construction permit"])])
def test_iowa_a_flag_of_n_or_blank_makes_no_permit(cons, npdes, kinds):
    r = ia(with_row(IA_ROWS, "66118", "progid", ConsPermit=cons, NPDESPermit=npdes))[0]["66118"]
    assert [p["kind_as_written"] for p in r["permits"]] == kinds


@pytest.mark.parametrize("value", ["U", "y", "1", "X"])
def test_iowa_a_permit_flag_the_reader_does_not_know_fails_the_read(value):
    with pytest.raises(base.UnknownWord):
        ia(with_row(IA_ROWS, "66118", "progid", NPDESPermit=value))


def test_iowa_the_permit_flags_change_the_permits_and_nothing_else():
    """Every fixture record with every flag swapped (Y and N) is the same record but for its permits."""
    swap = {"Y": "N", "N": "Y"}
    turned = [dict(a, ConsPermit=swap[a["ConsPermit"]], NPDESPermit=swap[a["NPDESPermit"]]) for a in IA_ROWS]
    a, b = ia()[0], ia(turned)[0]
    assert set(a) == set(b)
    for k in a:
        assert {**a[k], "permits": None} == {**b[k], "permits": None}, k
        assert a[k]["permits"] != b[k]["permits"], k
    assert IA.VERSION == 4


@pytest.mark.parametrize("flag,public", [(1, True), ("1", True), (0, False), ("0", False), (None, False), ("", False),
                                         (2, False), ("yes", False)])
def test_iowa_a_row_is_public_only_when_its_flag_is_exactly_one(flag, public):
    recs, dropped, _, _ = ia(with_row(IA_ROWS, "66118", "progid", PUBLICVIEW=flag))
    assert ("66118" in recs) is public
    assert dropped["not for public view"] == 1 + (not public)


@pytest.mark.parametrize("col", ["PUBLICVIEW", "facName", "Latitude", "Swine", "opStatus", "refPntTxt", "progid"])
def test_iowa_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        ia(without_column(IA_ROWS, col))
    assert e.value.kind == "columns"


@pytest.mark.parametrize("col,value", [("Latitude", "41.5"), ("Swine", "300"), ("facName", 12), ("stfacid", "x")])
def test_iowa_a_retyped_column_fails_the_read(col, value):
    with pytest.raises(base.ReadError) as e:
        ia(with_row(IA_ROWS, "66118", "progid", **{col: value}))
    assert e.value.kind == "columns"


def pair(**second):
    a = row_of(IA_ROWS, "66118", "progid")
    return IA_ROWS + [dict(a, stfacid=999000002, uniqueID=9000002, OBJECTID=9000002, LOCID=90000000002, **second)]


def test_iowa_rows_of_one_id_that_agree_are_one_operation_with_both_state_ids():
    recs, _, notes, withheld = ia(pair(MAPLABELNA="Another label", TownshipNa="OTHER"))
    assert recs["66118"]["link_ids"] == {"ia_st_fac_id": ["310426321", "999000002"]}
    assert notes["rows folded into another row's operation"] == 1 and withheld == ["71955"]


@pytest.mark.parametrize("change", [{"opStatus": "Inactive"}, {"Latitude": 42.5}, {"facName": "Another Farm"},
                                    {"Swine": 1}, {"colMthTxt": "GPS CODE (PSEUDO RANGE) DIFFERENTIAL"}])
def test_iowa_rows_of_one_id_that_differ_are_not_published(change):
    recs, dropped, _, withheld = ia(pair(**change))
    assert "66118" not in recs and "66118" in withheld
    assert dropped["rows of one facility id that disagree"] == 4


def test_iowa_every_row_of_a_repeated_id_is_checked():
    with pytest.raises(base.UnknownWord):
        ia(pair(opStatus="Pending"))
    rows = [dict(a, opStatus="Pending") if a["progid"] == "71955" and a["stfacid"] == 310199545 else a
            for a in IA_ROWS]
    with pytest.raises(base.UnknownWord):
        ia(rows)


@pytest.mark.parametrize("col", ["ConsPermit", "NPDESPermit"])
@pytest.mark.parametrize("value", ["U", "y", "X"])
def test_iowa_an_unknown_permit_flag_fails_the_read_on_any_row(col, value):
    """A flag the reader does not know stops the read wherever it stands: on a second row of one id (which would
    otherwise be set aside as disagreeing), and on the rows of an id already set aside."""
    with pytest.raises(base.UnknownWord) as e:
        ia(pair(**{col: value}))
    assert str(e.value) == f"a permit flag ({col}) the reader does not know" and e.value.kind == "unknown_word"
    rows = [dict(a, **{col: value}) if a["progid"] == "71955" else a for a in IA_ROWS]
    with pytest.raises(base.UnknownWord) as e:
        ia(rows)
    assert str(e.value) == f"a permit flag ({col}) the reader does not know" and e.value.kind == "unknown_word"
    one = [dict(a, **{col: value}) if a["progid"] == "71955" and a["stfacid"] == 310199545 else a for a in IA_ROWS]
    with pytest.raises(base.UnknownWord):
        ia(one)


def test_iowa_the_real_repeated_id_in_the_fixture_differs_in_its_point_method():
    rows = [a for a in IA_ROWS if a["progid"] == "71955"]
    assert {a["colMthTxt"] for a in rows} == {None, "INTERPOLATION-PHOTO"}


def test_iowa_a_blank_type_is_kept_as_none():
    r = ia()[0]["63972"]
    assert r["type_as_written"] is None and r["norm"]["status"] == "not_in_force"


def test_iowa_staff_and_contact_fields_never_reach_a_record():
    recs = ia()[0]
    text = json.dumps(list(recs.values()))
    assert not [d for d in DUMMIES if d in text]
    assert "99901" not in recs and "Example Learning Farm" not in text


# ------------------------------------------------------------------ telephone numbers in every written form

PHONES = ["5155550101", "(515)555-0101", "(515) 555-0101", "515/555/0101", "515.555.0101", "515 555 0101",
          "+1 515 555 0101", "1-515-555-0101", "+15155550101", "1 (515) 555-0101", "515  555  0101",
          "( 515 )  555 - 0101", "515 -- 555 // 0101"]


@pytest.mark.parametrize("phone", PHONES)
def test_a_telephone_number_in_any_form_fails_every_reader(phone):
    for build, rows, key, field, col in ((ia, IA_ROWS, "66118", "progid", "facName"),
                                         (mt, MT_ROWS, "MTG010157", "permitnumber", "sitename")):
        with pytest.raises(base.ReadError) as e:
            build(with_row(rows, key, field, **{col: f"Farm {phone}"}))
        assert e.value.kind == "record_check" and phone not in str(e.value)
    with pytest.raises(base.ReadError):
        ca([dict(r, place_address=f"1 Road {phone}") if r["facility_id"] == "229993" else r for r in CA_ROWS])


@pytest.mark.parametrize("text", ["2716 380th Street", "R5-2007-0035", "0211  Beef Cattle Feedlots",
                                  "Section 03, T091N, R31W", "PO Box 1234", "Route 2, Box 55"])
def test_ordinary_text_is_not_read_as_a_telephone_number(text):
    r = copy.deepcopy(ia()[0]["66118"])
    r["name_as_written"] = text          # a post office box is refused as an address on its own rule (item below)
    check_operation(r)


# ------------------------------------------------------------------ California

def test_california_folds_measures_into_facilities_and_counts_what_is_left_out():
    recs, dropped, notes, withheld = ca()
    assert len(CA_ROWS) == 22 and withheld == []
    assert dropped == {"measure with no facility": 2}
    assert len(recs) == len({r["facility_id"] for r in CA_ROWS} - {"NA"}) == 11
    assert notes["measures folded into facilities"] == 22 - 2 - 11


# the measures' statuses as written, and the reader's roll-up (any Active measure: in force)
CA_STATUS = {"773626": ({"Active", "Historical"}, "in_force"), "227847": ({"Historical"}, "not_in_force"),
             "251363": ({"Active", "Historical"}, "in_force"), "657091": ({"Historical"}, "not_in_force")}


@pytest.mark.parametrize("key", sorted(CA_STATUS))
def test_california_status_maps_as_written_out_here(key):
    r = ca()[0][key]
    assert ({p["status_as_written"] for p in r["permits"]}, r["norm"]["status"]) == CA_STATUS[key]
    # the list gives no facility status: the record carries none as the list's
    assert r["status_as_written"] is None


def test_california_a_facility_with_active_and_historical_measures_keeps_each_as_written():
    mixed = ca()[0]["773626"]
    assert {p["status_as_written"] for p in mixed["permits"]} == {"Active", "Historical"}
    with pytest.raises(base.UnknownWord):
        ca([dict(CA_ROWS[0], status="Pending")] + CA_ROWS[1:])


def test_california_a_facility_in_force_only_by_an_unregulated_entry_keeps_the_word():
    recs, _, notes, _ = ca()
    assert notes["in force by an Unregulated placeholder only"] == 1
    r = recs["251363"]
    assert r["norm"]["status"] == "in_force"
    assert [p["kind_as_written"] for p in r["permits"] if p["status_as_written"] == "Active"] == ["Unregulated"]


def test_california_text_and_point_are_the_sources_own():
    recs = ca()[0]
    for key, r in recs.items():
        a = next(x for x in CA_ROWS if x["facility_id"] == key)
        name = a["facility_name"].rstrip()
        assert r["name_as_written"] == (None if name in ("NA", "") else name)
        assert r["county_as_written"] == a["place_county"]
        if a["latitude_decimal_degrees"] != "NaN":
            assert (r["lat"], r["lon"]) == (float(a["latitude_decimal_degrees"]), float(a["longitude_decimal_degrees"]))
            assert r["point_basis"] == "site"
        else:
            assert r["lat"] is None and r["point_basis"] == "none"
    assert recs["229993"]["permits"][0]["dates_as_written"]["Effective Date"] == "2002-04-10"


def test_california_a_point_outside_the_state_is_kept_and_marked():
    recs, _, notes, _ = ca()
    r = recs["657091"]
    assert r["lon"] > 0 and r["point_outside_box"] is True and notes["points outside the state's box"] == 1


def test_california_family_from_the_subtype_population_then_the_type_word():
    recs = ca()[0]
    assert recs["229993"]["norm"]["family"] == "cattle"            # Mature dairy cattle 4600
    assert recs["705801"]["norm"]["family"] == "poultry"
    assert recs["215701"]["norm"]["family"] == "swine"             # Hogs (type word or subtype)
    assert recs["230195"]["norm"]["family"] == "cattle"            # Feedlots with heifers counted
    assert recs["233909"]["norm"]["family"] == "not_stated"        # Feedlots, no population
    assert recs["727169"]["norm"]["family"] == "other"             # Horses
    assert recs["229993"]["animals_as_written"] == [{"label": "Population", "kind": "Mature dairy cattle",
                                                     "count": "4600"}]


def test_california_types_are_never_joined_into_text_no_row_wrote():
    recs = ca()[0]
    assert recs["773626"]["type_as_written"] == "Dairies" and "types_as_written" not in recs["773626"]
    first = next(i for i, r in enumerate(CA_ROWS) if r["facility_id"] == "773626")
    rows = [dict(r, cafo_type="Poultry") if i == first else r for i, r in enumerate(CA_ROWS)]
    r = ca(rows)[0]["773626"]
    assert r["type_as_written"] is None and r["types_as_written"] == ["Dairies", "Poultry"]
    assert sorted(p["type_as_written"] for p in r["permits"]) == sorted(
        x["cafo_type"] for x in rows if x["facility_id"] == "773626")


def test_california_measures_that_disagree_on_the_facility_are_not_published():
    first = next(i for i, r in enumerate(CA_ROWS) if r["facility_id"] == "773626")
    rows = [dict(r, facility_name="Another Dairy") if i == first else r for i, r in enumerate(CA_ROWS)]
    recs, dropped, _, withheld = ca(rows)
    assert "773626" not in recs and withheld == ["773626"]
    assert dropped["measures of a facility that disagree"] == sum(1 for r in CA_ROWS if r["facility_id"] == "773626")


def test_california_a_row_cut_short_fails_the_read():
    lines = CA_BYTES.decode("utf-8-sig").split("\n")
    name = CA_ROWS[2]["facility_name"]
    lines[3] = lines[3][:lines[3].index(name) + len(name) + 1]          # the row ends after the facility's name
    with pytest.raises(base.ReadError) as e:
        base.csv_rows("\n".join(lines).encode())
    assert e.value.kind == "malformed"


@pytest.mark.parametrize("body", [b'"a","b"\n"1","2\n', b'"a","b"\n"1"x,"2"\n', b'"a","b"\n"1","2","3"\n',
                                  b'"a","a"\n"1","2"\n', b''])
def test_a_malformed_file_fails_the_read(body):
    with pytest.raises(base.ReadError):
        base.csv_rows(body)


@pytest.mark.parametrize("col,value", [("latitude_decimal_degrees", "about 36"), ("cafo_population", "many"),
                                       ("effective_date", "July 2003"),
                                       ("longitude_decimal_degrees", "NaN")])
def test_california_a_consumed_column_with_another_kind_of_value_fails(col, value):
    rows = [dict(r, **{col: value}) if r["facility_id"] == "229993" else r for r in CA_ROWS]
    with pytest.raises(base.ReadError) as e:
        ca(rows)
    assert e.value.kind == "columns"


def test_california_a_missing_column_fails_the_read():
    with pytest.raises(base.ReadError) as e:
        ca(without_column(CA_ROWS, "place_county"))
    assert e.value.kind == "columns"


def test_california_the_operator_never_reaches_a_record():
    text = json.dumps(list(ca()[0].values()))
    assert not [d for d in DUMMIES if d in text]


# ------------------------------------------------------------------ Montana

MT_STATUS = {"MTG010176": ("Expired", "not_in_force"), "MTG010231": ("Expired", "not_in_force"),
             "MTG010157": ("Effective", "in_force"), "MTG010228": ("Effective", "in_force")}


@pytest.mark.parametrize("key", sorted(MT_STATUS))
def test_montana_status_maps_as_written_out_here(key):
    r = mt()[0][key]
    assert (r["status_as_written"], r["norm"]["status"]) == MT_STATUS[key]


def test_montana_points_are_not_stated_and_no_address_town_or_county_is_kept():
    recs, dropped, notes, withheld = mt()
    assert len(recs) == len(MT_ROWS) == 12 and notes == {} and dropped == {} and withheld == []
    for r in recs.values():
        assert r["point_basis"] == "not_stated"
        assert (r["address_as_written"], r["address_basis"], r["town_as_written"], r["county_as_written"]) == \
            (None, None, None, None)
    rows = with_row(MT_ROWS, "MTG010157", "permitnumber", address="PO Box 123", city="Helena")
    assert "PO Box" not in json.dumps(mt(rows)[0]["MTG010157"]) and "Helena" not in json.dumps(mt(rows)[0])


@pytest.mark.parametrize("key,family,type_", [
    ("MTG010053", "cattle", "Beef Cattle Feedlots (industry code 0211)"),
    ("MTG010225", "cattle", "Dairy Farms (industry code 0241)"),
    ("MTG010157", "swine", "Hogs (industry code 0213)"),
    ("MTG010228", "poultry", "Chicken Eggs (industry code 0252)"),
    ("MTG010278", "poultry", "Poultry And Eggs (industry code 0259)"),
    ("MTG010230", "other", "Horses And Other Equines (industry code 0272)"),
    ("MTG010176", "not_stated", "Livestock (industry code 5154)"),
    ("MTG010216", "not_stated", "General Livestock (industry code 0219)"),
    ("MTG010259", "not_stated", None),
])
def test_montana_family_from_the_sic_code(key, family, type_):
    recs = mt()[0]
    assert recs[key]["norm"]["family"] == family
    assert recs[key]["type_as_written"] == type_


@pytest.mark.parametrize("col", ["sitename", "latitude", "longitude", "siccode", "externalpermitstatus"])
def test_montana_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        mt(without_column(MT_ROWS, col))
    assert e.value.kind == "columns"


@pytest.mark.parametrize("col,value", [("latitude", "45.1"), ("siccode", 211), ("effectivedate", "2012-10-11")])
def test_montana_a_retyped_column_fails_the_read(col, value):
    with pytest.raises(base.ReadError) as e:
        mt(with_row(MT_ROWS, "MTG010157", "permitnumber", **{col: value}))
    assert e.value.kind == "columns"


def test_montana_rows_of_one_permit_that_differ_are_not_published():
    a = row_of(MT_ROWS, "MTG010157", "permitnumber")
    recs, dropped, _, withheld = mt(MT_ROWS + [dict(a, objectid=99999)])
    assert "MTG010157" in recs and withheld == []
    recs, dropped, _, withheld = mt(MT_ROWS + [dict(a, objectid=99999, externalpermitstatus="Expired")])
    assert "MTG010157" not in recs and withheld == ["MTG010157"] and dropped == {"rows of one permit that disagree": 2}


def test_montana_trailing_blanks_are_trimmed_and_nothing_else():
    rows = with_row(MT_ROWS, "MTG010157", "permitnumber", sitename="EXAMPLE  HOG FARM  ")
    assert mt(rows)[0]["MTG010157"]["name_as_written"] == "EXAMPLE  HOG FARM"


def test_montana_dates_are_the_layers_with_its_labels():
    r = mt()[0]["MTG010176"]
    assert r["dates_as_written"]["Effective date"] == "2012-10-11"
    assert list(r["dates_as_written"]) == ["Effective date", "Expiration date", "Final determination issuance date",
                                           "Last inspection date"]
    for rec in mt()[0].values():
        assert set(rec["dates_as_written"]) <= {"Effective date", "Expiration date",
                                                "Final determination issuance date", "Last inspection date"}
    assert r["permits"] == [{"number": "MTG010176", "kind_as_written": "Concentrated Animal Feeding Operations",
                             "status_as_written": "Expired"}]


def test_montana_permittee_contact_title_and_address_never_reach_a_record():
    text = json.dumps(list(mt()[0].values()))
    assert not [d for d in DUMMIES if d in text]


# ------------------------------------------------------------------ every reader

@pytest.mark.parametrize("reader", ["ia", "ca", "mt"])
def test_ids_and_records_are_stable_across_two_reads_in_a_different_row_order(reader):
    build, rows = {"ia": (lambda x: ia(x)[0], IA_ROWS), "ca": (lambda x: ca(x)[0], CA_ROWS),
                   "mt": (lambda x: mt(x)[0], MT_ROWS)}[reader]
    a, b = build(rows), build(list(reversed(copy.deepcopy(rows))))
    assert list(a) == list(b) and a == b


def test_every_point_basis_value_is_proven():
    seen = {r["point_basis"] for r in list(ia()[0].values()) + list(ca()[0].values()) + list(mt()[0].values())}
    for shape in SHAPES["one_agency_id_several_sites"] + SHAPES["feature_point_with_receiving_water"]:
        seen.add(shape["point_basis"])
    epa = operation("us-epa-icis-cafo", "KS0099999", "MO", lat=38.9, lon=-94.6, point_basis="epa_facility",
                    status_as_written="EFF", read_at=AT, norm={"family": "not_stated", "status": "in_force",
                                                               "class_as_listed": None})
    check_operation(epa)
    seen.add(epa["point_basis"])
    assert seen == set(POINT_BASIS)


# ------------------------------------------------------------------ the record check

def good() -> dict:
    return copy.deepcopy(ia()[0]["66118"])


def test_every_record_of_the_fixtures_has_every_key_in_order():
    for r in list(ia()[0].values()) + list(ca()[0].values()) + list(mt()[0].values()):
        assert [k for k in KEYS if k in r] == list(r)


@pytest.mark.parametrize("change,why", [
    ({"operation_id": "ia-dnr-afo:1"}, "operation_id"),
    ({"source_key": " 66118"}, "source_key"),
    ({"lat": None}, "one without the other"),
    ({"lon": -80.0}, "outside the state's box"),
    ({"point_basis": "town"}, "point_basis"),
    ({"point_basis": "none"}, "point_basis"),
    ({"name_as_written": "Farm  "}, "trailing blanks"),
    ({"name_as_written": ""}, "blank"),
    ({"state": "ZZ"}, "box"),
    ({"read_at": "2026-12-22"}, "read_at"),
    ({"norm": {"family": "goats", "status": "in_force", "class_as_listed": None}}, "norm.family"),
    ({"norm": {"family": "swine", "status": "active", "class_as_listed": None}}, "norm.status"),
    ({"contact_phone": "515-555-0101"}, "unknown keys"),
    ({"owner_email": "owner@example.org"}, "unknown keys"),
    ({"address_as_written": "1 Example Road, call (515) 555-0102"}, "telephone"),
    ({"name_as_written": "Farm, owner@example.org"}, "e-mail"),
    ({"permits": [{"number": None, "contact": "x"}]}, "permits"),
    ({"animals_as_written": [{"kind": "Swine", "count": 1}]}, "animals"),
    ({"link_ids": {"ia_st_fac_id": 310749385}}, "link_ids"),
    ({"address_basis": "mailing"}, "address_basis"),
    ({"name_as_written": "Farm 5155550101"}, "telephone"),
    ({"town_as_written": "(515)555-0101"}, "telephone"),
    ({"county_as_written": "515/555/0101"}, "telephone"),
    ({"types_as_written": ["Dairies"]}, "types_as_written"),
])
def test_the_check_rejects_a_record_that_breaks_a_rule(change, why):
    r = good()
    r.update(change)
    with pytest.raises(OperationError, match=why):
        check_operation(r)


def test_a_point_outside_the_box_passes_only_when_marked():
    r = good()
    r.update(lon=-97.5)
    with pytest.raises(OperationError):
        check_operation(r)
    rebuilt = operation(r["source_id"], r["source_key"], "IA", **{k: v for k, v in r.items()
                                                                     if k not in ("source_id", "source_key", "state",
                                                                                  "operation_id")})
    assert rebuilt["point_outside_box"] is True
    check_operation(rebuilt)


def test_family_of_one_two_or_no_families():
    assert family_of({"cattle"}) == "cattle"
    assert family_of({"cattle", "swine"}) == "mixed"
    assert family_of(set()) == family_of({None}) == "not_stated"
    assert set(FAMILIES) == {"cattle", "swine", "poultry", "other", "mixed", "not_stated"}


@pytest.mark.parametrize("shape,source_id,state", [("one_agency_id_several_sites", "mn-mpca-feedlots", "MN"),
                                                    ("feature_point_with_receiving_water", "mo-dnr-afo", "MO")])
def test_the_two_shapes_later_readers_need_pass_the_check(shape, source_id, state):
    recs = [operation(source_id, s["source_key"], state, read_at=AT,
                      **{k: v for k, v in s.items() if k != "source_key"}) for s in SHAPES[shape]]
    recs = base.check_records(recs)
    if shape == "one_agency_id_several_sites":
        assert len(recs) == 2 and len({r["operation_id"] for r in recs}) == 2
        assert {r["link_ids"]["mn_ai_id"] for r in recs} == {"99001"}
    else:
        r = recs[0]
        assert (r["point_basis"], r["point_words"], r["receiving_water_as_written"]) == \
            ("feature", "Outfall Pipe", "Tributary to Example Creek")


def test_two_records_with_one_id_fail_the_read():
    r = good()
    with pytest.raises(base.ReadError, match="share an operation_id"):
        base.check_records([r, copy.deepcopy(r)])


def test_every_state_box_holds_its_readers_points():
    assert set(STATE_BOX) >= {IA.STATE, CA.STATE, MT.STATE, "MN", "MO"}
    for w, s, e, n in STATE_BOX.values():
        assert w < e < 0 and 0 < s < n


def test_there_is_a_box_for_every_state_the_district_of_columbia_and_puerto_rico():
    rows = json.loads((Path(__file__).resolve().parents[2] / "data" / "operation-sources.json").read_text())
    assert set(STATE_BOX) == {r["state"] for r in rows["jurisdictions"]} and len(STATE_BOX) == 52
    assert STATE_BOX["AK"][0] == -180.0                  # Alaska's box ends at the 180th meridian
    assert in_box("AK", 52.0, -176.6) and not in_box("AK", 52.9, 173.2)
    assert in_box("HI", 21.3, -157.9) and in_box("PR", 18.2, -66.5) and in_box("DC", 38.9, -77.0)



# ------------------------------------------------------------------ source keys by their declared patterns

def test_the_key_patterns_hold_every_real_key_of_the_fixtures():
    assert all(IA.KEY.fullmatch(a["progid"]) for a in IA_ROWS)
    assert all(CA.KEY.fullmatch(r["facility_id"]) for r in CA_ROWS if r["facility_id"] != "NA")
    assert all(MT.KEY.fullmatch(a["permitnumber"]) for a in MT_ROWS)


@pytest.mark.parametrize("key", ["owner@example.org", "515-555-0101", "6611", "66118 ", "A66118", ""])
def test_iowa_a_key_outside_its_pattern_is_not_published_and_never_named(key):
    recs, dropped, notes, withheld = ia(with_row(IA_ROWS, "66118", "progid", progid=key))
    assert dropped["key outside its pattern"] == 1 and key not in recs and "66118" not in recs
    assert key not in withheld and (not key or key not in json.dumps([list(recs), dropped, notes, withheld]))


def test_iowa_conflicting_rows_with_a_bad_key_are_never_logged():
    a = row_of(IA_ROWS, "66118", "progid")
    rows = IA_ROWS + [dict(a, progid="owner@example.org"), dict(a, progid="owner@example.org", facName="Other",
                                                                stfacid=1, uniqueID=9000003)]
    recs, dropped, _, withheld = ia(rows)
    assert dropped["key outside its pattern"] == 2 and "owner@example.org" not in withheld


@pytest.mark.parametrize("key", ["12A", "1234567890", "owner@example.org"])
def test_california_a_key_outside_its_pattern_is_not_published(key):
    rows = [dict(r, facility_id=key) if r["facility_id"] == "229993" else r for r in CA_ROWS]
    recs, dropped, _, withheld = ca(rows)
    assert dropped["key outside its pattern"] == 1 and key not in recs and withheld == []


def test_montana_a_key_outside_its_pattern_is_not_published():
    recs, dropped, _, withheld = mt(with_row(MT_ROWS, "MTG010157", "permitnumber", permitnumber="515-555-0101"))
    assert dropped == {"key outside its pattern": 1} and len(recs) == 11 and withheld == []


def test_an_id_field_holding_a_telephone_number_fails_the_read():
    rows = [dict(r, wdid="515-555-0101") if r["facility_id"] == "229993" else r for r in CA_ROWS]
    with pytest.raises(base.ReadError) as e:
        ca(rows)
    assert e.value.kind == "record_check"
    r = good()
    r["link_ids"] = {"ia_st_fac_id": "515-555-0101"}
    with pytest.raises(OperationError, match="telephone"):
        check_operation(r)
    r["link_ids"] = {"ia_st_fac_id": "owner@example.org"}
    with pytest.raises(OperationError, match="e-mail"):
        check_operation(r)


# ------------------------------------------------------------------ last fixes on the readers

def test_iowa_an_unknown_reference_word_is_not_stated_whatever_the_method():
    recs = ia(with_row(IA_ROWS, "66118", "progid", refPntTxt="UNKNOWN", colMthTxt="ADDRESS MATCHING-DIGITIZED"))[0]
    assert recs["66118"]["point_basis"] == "not_stated" and recs["66118"]["point_words"] == "UNKNOWN"
    assert ia()[0]["60093"]["point_basis"] == "address_match"       # a known word and a known method: unchanged


def test_california_one_measure_listed_twice_with_different_animal_units_is_withheld():
    r = next(x for x in CA_ROWS if x["facility_id"] == "229993")
    rows = [x for x in CA_ROWS if x is not r] + [dict(r, animal_equivalent_units_aeu="111.125"),
                                                 dict(r, animal_equivalent_units_aeu="222.375")]
    recs, dropped, notes, withheld = ca(rows)
    assert "229993" not in recs and withheld == ["229993"] and dropped["measures of a facility that disagree"] == 2
    recs, _, notes2, withheld = ca(CA_ROWS + [dict(r)])                 # the same measure word for word: one
    assert "229993" in recs and withheld == [] and len(recs["229993"]["permits"]) == 1


def test_california_a_withheld_facility_is_counted_nowhere_else():
    first = next(i for i, x in enumerate(CA_ROWS) if x["facility_id"] == "251363")
    rows = [dict(x, facility_name="Another Name") if i == first else x for i, x in enumerate(CA_ROWS)]
    recs, dropped, notes, withheld = ca(rows)
    assert withheld == ["251363"] and "in force by an Unregulated placeholder only" not in notes
    n = sum(1 for x in CA_ROWS if x["facility_id"] == "251363")
    assert notes["measures folded into facilities"] == 22 - 2 - n - len(recs)


def test_montana_conflicting_rows_are_counted_as_withheld_and_never_as_folded():
    a = row_of(MT_ROWS, "MTG010157", "permitnumber")
    rows = MT_ROWS + [dict(a, objectid=99998, sitename="B"), dict(a, objectid=99999, sitename="C")]
    recs, dropped, notes, withheld = mt(rows)
    assert withheld == ["MTG010157"] and dropped == {"rows of one permit that disagree": 3}
    assert "rows folded into another row's operation" not in notes


def test_a_type_missing_on_one_measure_does_not_contradict_the_other():
    first = next(i for i, x in enumerate(CA_ROWS) if x["facility_id"] == "773626")
    rows = [dict(x, cafo_type="NA") if i == first else x for i, x in enumerate(CA_ROWS)]
    r = ca(rows)[0]["773626"]
    assert r["type_as_written"] == "Dairies" and "types_as_written" not in r


# ------------------------------------------------------------------ the fixtures themselves

def test_every_fixture_row_left_out_as_non_public_is_invented_and_every_contact_cell_a_dummy():
    hidden = [a for a in IA_ROWS if a["PUBLICVIEW"] not in (1, "1")]
    assert hidden and all(a["progid"] == "99901" and a["facName"].startswith("Example")
                          and a["LocAddress"].startswith("100 Example") and a["CityName"] == "Exampleton"
                          and a["countyName"] == "Example" and a["stfacid"] == 999000001 for a in hidden)
    assert {a["collectBy"] for a in IA_ROWS} <= {None, "", "example.staff"}
    assert {a["locComment"] for a in IA_ROWS} <= {None, "", "dummy comment"}
    assert {r["agency_name"] for r in CA_ROWS} <= {"Example Operator", "NA"}
    assert {r["reg_measure_title"] for r in CA_ROWS} == {"Example measure title"}
    assert {r["reg_measure_description"] for r in CA_ROWS} <= {"NA", "Example measure description"}
    assert {a["permittee"] for a in MT_ROWS} == {"Example Permittee"}
    assert {a["title"] for a in MT_ROWS} <= {"", None, "Example title"}
    assert all("Example Road" in a["address"] and a["city"] == "Exampleville" and a["zip"] == "59000" for a in MT_ROWS)
    for shape in SHAPES["one_agency_id_several_sites"] + SHAPES["feature_point_with_receiving_water"]:
        assert shape["name_as_written"].startswith("Example") and "Example" in shape["address_as_written"]


# ------------------------------------------------------------------ animals in words

# the column names that are codes, never words a reader may print as a kind or a label
CODE_COLUMNS = {"CattleDair", "CattleBeef", "SheepLGoat", "AnimalUnit", "cafo_population", "cafo_subtype", "cafo_type",
                "animal_equivalent_units_aeu", "siccode"}
CODE = re.compile(r"[a-z][A-Z]|_")         # a camel-case join or an underscore


def _words(text):
    return isinstance(text, str) and text == text.strip() and text and not CODE.search(text) \
        and text not in CODE_COLUMNS and not any(c in text for c in CODE_COLUMNS)


def test_every_animal_entry_of_every_reader_is_words_with_the_three_keys_only():
    seen = 0
    for recs in (ia()[0], ca()[0], mt()[0]):
        for r in recs.values():
            for a in r["animals_as_written"]:
                seen += 1
                assert set(a) <= {"label", "kind", "count"} and {"kind", "count"} <= set(a)
                assert _words(a["kind"]), a["kind"]
                assert "label" not in a or _words(a["label"]), a.get("label")
    assert seen > 10


def test_iowa_each_head_column_has_its_kind_in_words_and_the_label_head():
    # each column's words are written out here, not read from the reader's table, and each column gets its own count,
    # so a kind on the wrong column or a count on the wrong kind fails
    expect = [("Swine", "Swine"), ("CattleDair", "Dairy cattle"), ("CattleBeef", "Beef cattle"),
              ("Chickens", "Chickens"), ("Turkeys", "Turkeys"), ("SheepLGoat", "Sheep, lamb, goats"),
              ("Horses", "Horses"), ("Other", "Other animals")]
    assert [c for c, _ in expect] == list(IA.HEADS)
    counts = {c: 11 + i for i, (c, _) in enumerate(expect)}
    rows = with_row(IA_ROWS, "61264", "progid", **counts)
    animals = ia(rows)[0]["61264"]["animals_as_written"]
    assert animals == [{"label": "Head", "kind": k, "count": counts[c]} for c, k in expect]
    assert ia(rows)[0]["61264"]["norm"]["family"] == "mixed"
    # one column alone: its own kind, its own count, its own family
    alone = with_row(IA_ROWS, "61264", "progid", **{c: (23 if c == "CattleBeef" else 0) for c, _ in expect})
    rec = ia(alone)[0]["61264"]
    assert rec["animals_as_written"] == [{"label": "Head", "kind": "Beef cattle", "count": 23}]
    assert rec["norm"]["family"] == "cattle"


def test_california_the_kind_is_the_subtype_as_written_and_the_label_population():
    # each record's entries against the list's own rows of that facility: the subtype as written with its population,
    # once each, in the order of the measures
    seen = 0
    for key, r in ca()[0].items():
        mine = sorted((a for a in CA_ROWS if (a.get("facility_id") or "").strip() == key),
                      key=lambda a: a.get("reg_measure_id") or "")
        want = []
        for a in mine:
            sub, pop = (a.get("cafo_subtype") or "").strip(), (a.get("cafo_population") or "").strip()
            try:
                above_zero = float(pop) > 0
            except ValueError:
                above_zero = False
            entry = {"label": "Population", "kind": sub, "count": pop}
            if sub and above_zero and entry not in want:
                want.append(entry)
        assert r["animals_as_written"] == want, key
        seen += len(want)
    assert seen >= 5



# ------------------------------------------------------------------ a post office box is never an operation's place

from operations.schema import composed, po_box, without_po_box  # noqa: E402

# the forms the lists write a post office box in (invented numbers and street words)
PO_BOXES = ["P.O. Box 12", "PO Box 12", "PO BOX 123, Example Street", "P O Box 123", "p.o. box 12",
            "Post Office Box 12", "POB 12", "P.O.B. 12", "Box 12", "Box 123 Highway", "RR 2 Box 12", "RR. 2 Box 12",
            "R.R. 2 - Box 123", "RR 2 - Box 123", "Rural Route 2 Box 12", "Rural Route 2 PO Box 12", "Route 2 Box 12",
            "Rt 2 Box 123", "Rte 2, Box 12", "RFD 2 Box 12", "Box #12", "1200 Example Street SW P.O. Box 1200"]
# street addresses that hold the word box, or a rural route with no box: places, kept as written
PLACES = ["12 Boxelder Rd", "Box Canyon Rd", "12 Box Elder Lane", "Boxwood Farm Road", "1200 Example Avenue Box 3",
          "1200 120th Street, Box 120", "120 N Street Box 12", "RR 2", "Rural Route 2", "Route 2", "12 Poblano Road",
          "1200 Example Road"]


# every other form of an address that receives mail only: a box run together or written "Bx", a post office drawer or a
# bare drawer, a private mailbox, a lock box, a highway contract or rural route box, general delivery
MAIL_ONLY = ["POBox12", "PO Bx 12", "P.O. Bx 12", "pobox 12", "Post Office Drawer 5", "PO Drawer 5", "P.O. Drawer 5",
             "Drawer 5", "Drawer #5", "PMB 12", "P.M.B. 12", "1200 Example Street PMB 12", "Private Mailbox 12",
             "Lock Box 5", "Lockbox 5", "HC 61 Box 5", "HC 61, Box 5", "HCR 61 Box 5", "Highway Contract 61 Box 5",
             "Star Route 2 Box 5", "RR 2 Box 12", "RR 2 Bx 12", "Rt 3 Box 7", "General Delivery",
             "General Delivery, Exampleton", "Post Office Bx 12", "Post Office Box A", "Drawer A", "Drawer A, Exampleton",
             "PMB A12", "PMB A", "HC 61 Box A", "RR 2 Box 12A", "Box A", "Lock Box A", "General Delivery Exampleton"]
# street names that hold those words: places, kept as written
MAIL_PLACES = ["Box Elder Rd", "12 Boxwood", "Boxcar Ln", "5 Post Office Rd", "Box Butte Ave", "12 Drawbridge Rd",
               "Lockwood Dr", "12 Box Elder Rd", "120 Boxcar Lane", "5 Post Office Road", "12 Lockwood Drive",
               "HC 61", "Star Route 2", "12 Lock Street", "General Delivery Rd", "12 General Delivery Rd",
               "12 General Delivery Road", "5 General Delivery Lane", "Drawer Ln", "12 Drawer Lane", "Box Alder Rd",
               "Route 66", "12 Route 9", "PMB Farms Rd", "Lock Boxer Way"]


@pytest.mark.parametrize("text", PO_BOXES + MAIL_ONLY)
def test_a_post_office_box_in_every_written_form_is_read_as_one(text):
    assert po_box(text) is True


@pytest.mark.parametrize("text", PLACES + MAIL_PLACES)
def test_a_street_address_that_holds_the_word_box_is_a_place(text):
    assert po_box(text) is False


@pytest.mark.parametrize("text", MAIL_ONLY)
def test_every_mail_only_form_is_left_out_where_records_are_checked(text):
    r = good()
    r.update(address_as_written=text, address_basis="location")
    kept = base.check_records([r])[0]
    assert (kept["address_as_written"], kept["address_basis"]) == (None, None)


@pytest.mark.parametrize("text", MAIL_PLACES)
def test_a_street_name_holding_a_mail_word_is_kept_where_records_are_checked(text):
    r = good()
    r.update(address_as_written=text, address_basis="location")
    kept = base.check_records([r])[0]
    assert (kept["address_as_written"], kept["address_basis"]) == (text, "location")


@pytest.mark.parametrize("text", PO_BOXES[:4] + ["Rural Route 2 Box 12", "Box 12"])
def test_iowa_a_post_office_box_is_left_out_and_the_town_and_county_stay(text):
    before = ia()[0]["66118"]
    rec = ia(with_row(IA_ROWS, "66118", "progid", LocAddress=text))[0]["66118"]
    assert (rec["address_as_written"], rec["address_basis"]) == (None, None)
    assert (rec["town_as_written"], rec["county_as_written"]) == (before["town_as_written"], before["county_as_written"])
    assert {k: v for k, v in rec.items() if k not in ("address_as_written", "address_basis")} == \
        {k: v for k, v in before.items() if k not in ("address_as_written", "address_basis")}


@pytest.mark.parametrize("text", PLACES[:7])
def test_iowa_a_street_address_with_the_word_box_is_kept_as_written(text):
    rec = ia(with_row(IA_ROWS, "66118", "progid", LocAddress=text))[0]["66118"]
    assert (rec["address_as_written"], rec["address_basis"]) == (text, "location")


def test_california_a_post_office_box_is_left_out_and_the_town_and_county_stay():
    rows = [dict(r, place_address="PO Box 123") if r["facility_id"] == "773626" else r for r in CA_ROWS]
    before, rec = ca()[0]["773626"], ca(rows)[0]["773626"]
    assert (rec["address_as_written"], rec["address_basis"]) == (None, None)
    assert (rec["town_as_written"], rec["county_as_written"]) == (before["town_as_written"], before["county_as_written"])


ROUTE_SIGN_BOXES = ["R#2 Box 5", "R #2 Box 5", "R# 2, Box 5", "r#12 box 120", "R # 2 - Box 5A"]
ROUTE_SIGN_PLACES = ["R#2", "R #2", "R# 2", "R2 Example Road", "Ranch #2 Road"]


@pytest.mark.parametrize("text", ROUTE_SIGN_BOXES)
def test_a_rural_route_written_with_the_number_sign_and_a_box_receives_mail_only(text):
    assert po_box(text) is True
    r = good()
    r.update(address_as_written=text, address_basis="location")
    kept = base.check_records([r])[0]
    assert (kept["address_as_written"], kept["address_basis"]) == (None, None)


@pytest.mark.parametrize("text", ROUTE_SIGN_PLACES)
def test_a_rural_route_with_the_number_sign_and_no_box_is_kept(text):
    assert po_box(text) is False


# ------------------------------------------------------------------ a placeholder is no address and no town

from operations.schema import PLACEHOLDERS, placeholder, without_placeholders  # noqa: E402

PLACEHOLDER_TEXTS = ["Address Unknown", "ADDRESS UNKNOWN", "address unknown.", "Unknown", "UNKNOWN", "TBD", "tbd.",
                     "N/A", "n/a", "NA", "None", "NONE", "Not Available", "not applicable", "  TBD  ",
                     "Address  Unknown", "Not Applicable.", "(UNKNOWN ADDRESS)", "(UNKNOWN CITY)", "(Unknown)",
                     "( unknown address )", "Unknown Address", "unknown city", "CONFIDENTIAL", "Confidential",
                     "(Confidential)", "(TBD.)", "(N/A)"]
NOT_PLACEHOLDERS = ["12 Unknown Rd", "Unknown Road", "TBD Farm Lane", "1200 Example Road", "NA Example Farms",
                    "Nashville", "Nonesuch Rd", "N/A Road", "Address Unknown 12", "Unknownville",
                    "Confidential Farm Road", "12 Confidential Lane", "(UNKNOWN ADDRESS) 12", "Unknown City Road",
                    "(Example Road)", "12 (Unknown) Rd"]


def test_the_placeholders_are_one_closed_list():
    assert PLACEHOLDERS == {"address unknown", "unknown", "tbd", "n/a", "na", "none", "not available",
                            "not applicable", "unknown address", "unknown city", "confidential"}


@pytest.mark.parametrize("text", PLACEHOLDER_TEXTS)
def test_a_placeholder_address_or_town_is_left_out_where_records_are_checked(text):
    assert placeholder(text) is True
    r = good()
    r.update(address_as_written=text.strip(), address_basis="location", town_as_written=text.strip())
    kept = base.check_records([r])[0]
    assert (kept["address_as_written"], kept["address_basis"], kept["town_as_written"]) == (None, None, None)
    assert kept["county_as_written"] == good()["county_as_written"]


@pytest.mark.parametrize("text", NOT_PLACEHOLDERS)
def test_a_longer_text_that_holds_a_placeholder_word_is_kept(text):
    assert placeholder(text) is False
    r = good()
    r.update(address_as_written=text, address_basis="location", town_as_written=text)
    kept = base.check_records([r])[0]
    assert (kept["address_as_written"], kept["address_basis"], kept["town_as_written"]) == (text, "location", text)


def test_a_placeholder_town_alone_goes_and_the_address_stays():
    r = good()
    r.update(address_as_written="1200 Example Road", address_basis="location", town_as_written="TBD")
    kept = without_placeholders(r)
    assert (kept["address_as_written"], kept["address_basis"], kept["town_as_written"]) == \
        ("1200 Example Road", "location", None)


def test_the_check_refuses_a_placeholder_address_or_town():
    for field in ("address_as_written", "town_as_written"):
        r = good()
        r.update(address_as_written="1200 Example Road", address_basis="location")
        r[field] = "Address Unknown"
        with pytest.raises(OperationError, match="placeholder"):
            check_operation(r)


# a mail route with nothing after it: no address (a route with its number, or a street then a box, is unchanged)
ROUTE_ALONE_TEXTS = ["Rural Route", "RURAL ROUTE", "rural route.", "  Rural   Route ", "RR", "rr", "RR.", "R.R.",
                     "Route", "ROUTE", "route."]


@pytest.mark.parametrize("text", ROUTE_ALONE_TEXTS)
def test_a_mail_route_with_no_number_is_no_address_and_the_town_stays(text):
    from operations.schema import route_alone
    assert route_alone(text) is True and po_box(text) is False
    r = good()
    r.update(address_as_written=text.strip(), address_basis="location")
    kept = base.check_records([r])[0]
    assert (kept["address_as_written"], kept["address_basis"]) == (None, None)
    assert (kept["town_as_written"], kept["county_as_written"]) == (good()["town_as_written"],
                                                                     good()["county_as_written"])
    r = good()
    r.update(address_as_written=text.strip(), address_basis="location")
    with pytest.raises(OperationError, match="placeholder"):
        check_operation(r)


@pytest.mark.parametrize("text", ["RR 2", "Rural Route 2", "Route 2", "Route 66", "12 Route 9", "Route 2 Example Rd",
                                  "Rural Route Road", "1200 Example Avenue Box 3", "1200 120th Street, Box 120"])
def test_a_route_with_its_number_or_a_street_then_a_box_is_still_kept(text):
    from operations.schema import route_alone
    assert route_alone(text) is False
    r = good()
    r.update(address_as_written=text, address_basis="location")
    kept = base.check_records([r])[0]
    assert (kept["address_as_written"], kept["address_basis"]) == (text, "location")


def test_a_new_reader_gets_the_rule_where_records_are_checked_without_calling_it():
    # a reader that builds its record with operation() and calls nothing else: the box goes at check_records
    rec = operation("mn-example-list", "E1", "MN", name_as_written="Example Hollow Farm",
                    address_as_written="Rural Route 2, Box 12", address_basis="location",
                    town_as_written="Exampleton", county_as_written="Example", point_basis="none", read_at=AT,
                    norm={"family": "cattle", "status": "in_force", "class_as_listed": None})
    street = dict(rec, address_as_written="12 Boxelder Rd")
    kept = base.check_records([rec])[0]
    assert (kept["address_as_written"], kept["address_basis"]) == (None, None)
    assert (kept["town_as_written"], kept["county_as_written"]) == ("Exampleton", "Example")
    assert base.check_records([street])[0]["address_as_written"] == "12 Boxelder Rd"


def test_the_check_refuses_a_post_office_box_that_did_not_pass_through_the_rule():
    r = good()
    r.update(address_as_written="P.O. Box 12", address_basis="location")
    with pytest.raises(OperationError, match="post office box"):
        check_operation(r)
    assert without_po_box(r)["address_as_written"] is None
    check_operation(r)


@pytest.mark.parametrize("url", ["ftp://example.org/x", "javascript:alert(1)", "example.org/facility?id=1",
                                 "https:///no-host", "https://example.org/a b", "http://[::1"])
def test_a_record_url_that_is_not_http_or_https_is_left_out_and_refused_by_the_check(url):
    r = good()
    r["record_url"] = url
    with pytest.raises(OperationError, match="record_url"):
        check_operation(r)
    assert base.check_records([r])[0]["record_url"] is None


# ------------------------------------------------------------------ California's time, page and status

@pytest.mark.parametrize("value,want", [
    ("2026-12-16T00:55:21.305199", "2026-12-16T00:55:21.305199Z"), ("2026-12-16T00:55:21", "2026-12-16T00:55:21Z"),
    ("2026-12-16T00:55:21Z", "2026-12-16T00:55:21Z"), ("2026-12-16T00:55:21.3+00:00", "2026-12-16T00:55:21.3Z"),
    ("2026-12-16T00:55:21.305199Z", "2026-12-16T00:55:21.305199Z"),
    ("2026-12-16T00:55:21-08:00", None), ("Dec. 16, 2026", None), ("", None), (None, None)])
def test_california_the_lists_utc_time_is_written_whole_with_its_zone(value, want):
    assert CA.updated(value) == want


def test_california_two_times_that_differ_only_in_the_fraction_stay_two_times():
    a, b = CA.updated("2026-12-16T00:55:21.305199"), CA.updated("2026-12-16T00:55:21.999999")
    assert a != b and not CA.same_update(a, b)


@pytest.mark.parametrize("stored,probed,same", [
    ("2026-12-16T00:55:21.305199", "2026-12-16T00:55:21.305199Z", True),     # kept from before the zone was written
    ("2026-12-16T00:55:21.305199", "2026-12-16T00:55:21.999999Z", False),
    ("2026-12-16T00:55:21.305199Z", "2026-12-16T00:55:21.305199Z", True),
    ("2026-12-16T00:55:21Z", "2026-12-16T00:55:21.305199Z", False),          # a time cut to the second is not the same
    (None, "2026-12-16T00:55:21.305199Z", False), ("Dec. 16, 2026", "2026-12-16T00:55:21.305199Z", False),
    ("2026-12-16T00:55:21.305199Z", None, False)])
def test_california_a_stored_time_compares_with_the_probe_by_its_whole_value(stored, probed, same):
    assert CA.same_update(stored, probed) is same


def test_california_records_carry_the_update_time_with_its_zone():
    assert {r["source_updated"] for r in ca()[0].values()} == {"2026-12-16T00:55:21.305199Z"}


def test_california_the_record_opens_the_agencys_facility_page_by_its_place_id():
    for key, r in ca()[0].items():
        assert r["record_url"] == ("https://ciwqs.waterboards.ca.gov/ciwqs/readOnly/CiwqsReportServlet"
                                   f"?inCommand=drilldown&reportName=facilityAtAGlance&placeID={key}")


def test_montana_and_iowa_status_is_the_lists_own_per_record():
    # Iowa gives a status per facility, Montana per permit (one permit a row, one row a record): the list's own words
    for r in mt()[0].values():
        assert r["status_as_written"] in ("Effective", "Expired")
        assert r["permits"][0]["status_as_written"] == r["status_as_written"]
    for r in ia()[0].values():
        assert r["status_as_written"] in ("Active", "Inactive")


# ------------------------------------------------------------------ Montana's codes and labels in words

@pytest.mark.parametrize("value,want", [
    ("0211  Beef Cattle Feedlots", "Beef Cattle Feedlots (industry code 0211)"),
    ("0212 Beef Cattle, Except Feedlots", "Beef Cattle, Except Feedlots (industry code 0212)"),
    ("0213", "Hogs (industry code 0213)"),                     # a code alone: DEQ's words for it
    ("0254", "Industry code 0254"),                            # a code DEQ gives no words for
    ("Example Livestock", "Example Livestock"),                # another form: as written
    (None, None)])
def test_montana_the_type_is_deqs_words_then_the_code_said_as_what_it_is(value, want):
    assert MT.type_words(value) == want


def test_montana_no_value_the_reader_writes_holds_a_doubled_blank():
    for r in mt()[0].values():
        for s in [r["type_as_written"], *r["dates_as_written"]]:
            assert s is None or "  " not in s
    # DEQ's own words are never changed: a doubled blank inside them stays
    assert MT.type_words("0211  Beef  Cattle") == "Beef  Cattle (industry code 0211)"


def test_composed_labels_are_single_spaced():
    assert composed("  Industry   code\t0211 ") == "Industry code 0211"


def test_the_readers_versions_are_raised_so_the_next_run_reads_each_list_whole():
    assert (IA.VERSION, CA.VERSION, MT.VERSION) == (4, 4, 3)


def test_the_shared_contact_blanking_changes_nothing_in_the_first_three_readers_results():
    # operations.base.blank_contact_groups is the one way the readers that fold rows blank a contact cell; over these
    # readers' fixtures (each row its own group, every text column read; California's coordinates are numbers written
    # as text and are read as numbers, never blanked) it blanks nothing and every result is the same
    for build, rows, cols in ((ia, IA_ROWS, [c for c, (k, _n) in IA.COLUMNS.items() if k == "text"]),
                              (mt, MT_ROWS, [c for c, (k, _n) in MT.COLUMNS.items() if k == "text"]),
                              (ca, CA_ROWS, [c for c in CA.NEEDED if not c.endswith("_decimal_degrees")])):
        groups, n = base.blank_contact_groups({i: [a] for i, a in enumerate(rows)}, cols)
        assert n == 0 and build([g[0] for g in groups.values()]) == build(rows)
