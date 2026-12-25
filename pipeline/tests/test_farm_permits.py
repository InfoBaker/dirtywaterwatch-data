"""The farm permit set (operations.farm_permits) on invented rows in the members' own columns: every permit number,
name and code pairing here is invented (the master general permits too, apart from FARM_MASTERS' own numbers, which
this file never uses as data). Expected verdicts and classes are written out here, never read from the module's
tables.

Run from pipeline/: python -m pytest tests/test_farm_permits.py -q
"""
from __future__ import annotations

import pytest

from operations import farm_permits as FP


def comp(n, code="CAF"):
    return {"EXTERNAL_PERMIT_NMBR": n, "COMPONENT_TYPE_CODE": code, "COMPONENT_TYPE_DESC": "Example"}


def perm(n, kind="NPD", master="", fti="NON-POTW", name="Example Farm", version="0"):
    return {"EXTERNAL_PERMIT_NMBR": n, "VERSION_NMBR": version, "PERMIT_TYPE_CODE": kind, "PERMIT_NAME": name,
            "MASTER_EXTERNAL_PERMIT_NMBR": master, "FACILITY_TYPE_INDICATOR": fti}


def sic(n, code, primary="Y"):
    return {"NPDES_ID": n, "SIC_CODE": code, "PRIMARY_INDICATOR_FLAG": primary}


def naics(n, code, primary="Y"):
    return {"NPDES_ID": n, "NAICS_CODE": code, "PRIMARY_INDICATOR_FLAG": primary}


def codes_of(sics=(), naicss=()):
    """industry_codes as read_codes builds them: the rows of the codes named, then the other primary rows."""
    s, n = [r for r in sics if FP.keep_sic(r)], [r for r in naicss if FP.keep_naics(r)]
    found = frozenset(FP.industry_codes(s, n))
    return FP.industry_codes(s, n, [r for r in sics if FP.keep_other_primary("SIC", found)(r)],
                             [r for r in naicss if FP.keep_other_primary("NAICS", found)(r)])


def decide(components=(), sics=(), naicss=(), permits=()):
    return FP.Selection(list(components), codes_of(sics, naicss)).decide(list(permits))


def classes(components=(), sics=(), naicss=(), permits=()):
    return FP.classify(list(components), codes_of(sics, naicss), list(permits))


# ------------------------------------------------------------------ industry codes

@pytest.mark.parametrize("scheme, code, kind", [
    ("SIC", "0211", "livestock"), ("SIC", "0212", "livestock"), ("SIC", "0213", "livestock"),
    ("SIC", "0214", "livestock"), ("SIC", "0219", "livestock"), ("SIC", "0241", "livestock"),
    ("SIC", "0251", "livestock"), ("SIC", "0252", "livestock"), ("SIC", "0253", "livestock"),
    ("SIC", "0259", "livestock"), ("SIC", "0272", "livestock"), ("SIC", "0291", "livestock"),
    ("SIC", "0254", "hatchery"), ("SIC", "0273", "aquatic"), ("SIC", "0921", "aquatic"),
    ("SIC", "0215", None), ("SIC", "0271", None), ("SIC", "2015", None), ("SIC", "0191", None),
    ("NAICS", "112111", "livestock"), ("NAICS", "112112", "livestock"), ("NAICS", "112120", "livestock"),
    ("NAICS", "112210", "livestock"), ("NAICS", "112310", "livestock"), ("NAICS", "112320", "livestock"),
    ("NAICS", "112330", "livestock"), ("NAICS", "112390", "livestock"), ("NAICS", "112410", "livestock"),
    ("NAICS", "112420", "livestock"), ("NAICS", "112990", "livestock"), ("NAICS", "112340", "hatchery"),
    ("NAICS", "112511", "aquatic"), ("NAICS", "112519", "aquatic"), ("NAICS", "112910", None),
    ("NAICS", "112920", None), ("NAICS", "112930", None), ("NAICS", "311615", None), ("NAICS", "111110", None),
])
def test_the_codes_each_kind_names(scheme, code, kind):
    assert FP.code_kind(scheme, code) == kind


def test_only_the_rows_of_codes_the_module_names_are_kept():
    assert FP.keep_sic(sic("XX9900001", "0241")) and not FP.keep_sic(sic("XX9900001", "4952"))
    assert FP.keep_naics(naics("XX9900001", "112511")) and not FP.keep_naics(naics("XX9900001", "221320"))
    codes = FP.industry_codes([sic("XX9900001", "0241", "N"), sic("XX9900002", "0921")], [naics("XX9900001", "112120")])
    assert codes == {"XX9900001": [("livestock", False), ("livestock", True)], "XX9900002": [("aquatic", True)]}
    assert FP.coded(codes) == {"XX9900001"}         # an aquatic code alone brings no number in


def test_the_component_rows_kept_are_every_cafo_row_and_the_stormwater_rows_of_coded_numbers():
    coded = {"XX9900001"}
    assert FP.keep_component(comp("XX9900009", "CAF"), coded)
    assert FP.keep_component(comp("XX9900001", "SWC"), coded) and FP.keep_component(comp("XX9900001", "SWI"), coded)
    assert not FP.keep_component(comp("XX9900002", "SWC"), coded)
    assert not FP.keep_component(comp("XX9900001", "POT"), coded)


# ------------------------------------------------------------------ rules 1 and 2

def test_the_cafo_component_is_a_candidate_whatever_its_codes_or_master():
    v = decide([comp("XX9900001")], [sic("XX9900001", "0921")],
               permits=[perm("XX9900001", "GPC", master="XXR990000"), perm("XXR990000", "NGP", name="Construction")])
    assert v == {"XX9900001": None}


@pytest.mark.parametrize("name", ["Example Animal Feeding Operations", "ECL CAFO", "Example Swine NPDES",
                                  "Wet Poultry Example", "", "XXG990000"])
def test_a_coverage_under_a_master_with_the_component_and_an_animal_blank_or_own_number_name_is_in(name):
    v = decide([comp("XXG990000")], permits=[perm("XXG990000", "NGP", name=name), perm("XX9900005", "GPC", "XXG990000")])
    assert v == {"XXG990000": None, "XX9900005": None}   # the master itself is decided by its type (classify)
    c = classes([comp("XXG990000")], permits=[perm("XXG990000", "NGP", name=name), perm("XX9900005", "GPC", "XXG990000")])
    assert c == {"XXG990000": ("master", "master general permits (not an operation)"), "XX9900005": ("npdes", None)}


def test_a_master_with_the_component_under_another_name_is_not_for_feeding_operations():
    """Maryland gives every component to each of its general permits: the name decides."""
    rows = [perm("XXG990000", "NGP", name="Example Swimming Pools"), perm("XX9900005", "GPC", "XXG990000"),
            perm("XX9900006", "GPC", "XXG990000")]
    v = decide([comp("XXG990000")], [sic("XX9900006", "0241")], permits=rows)
    assert v == {"XXG990000": None, "XX9900006": FP.COVERAGE_OTHER}   # XX9900005: no code, not a candidate
    assert FP.COVERAGE_OTHER == "coverages under a general permit not for feeding operations (livestock code only)"


def test_a_general_permit_in_the_table_is_for_feeding_operations_without_the_component(monkeypatch):
    rows = [perm("XXG990001", "NGP", name="Example Permit"), perm("XX9900007", "GPC", "XXG990001")]
    assert decide(permits=rows) == {}
    monkeypatch.setattr(FP, "FARM_MASTERS", frozenset({"XXG990001"}))
    assert decide(permits=rows) == {"XX9900007": None}


def test_a_master_with_neither_the_component_nor_a_place_in_the_table_is_not_one_whatever_its_name():
    rows = [perm("XXG990002", "NGP", name="Example CAFO General Permit"), perm("XX9900008", "GPC", "XXG990002")]
    assert decide(permits=rows) == {}
    assert decide(sics=[sic("XX9900008", "0213")], permits=rows) == {"XX9900008": FP.COVERAGE_OTHER}


# ------------------------------------------------------------------ rule 3

def test_an_individual_permit_whose_primary_code_is_a_livestock_code_is_in():
    assert decide(sics=[sic("XX0990001", "0241")], permits=[perm("XX0990001")]) == {"XX0990001": None}
    assert decide(naicss=[naics("XX0990002", "112990")], permits=[perm("XX0990002")]) == {"XX0990002": None}
    # a hatchery code beside a primary livestock code: in
    assert decide(sics=[sic("XX0990003", "0254"), sic("XX0990003", "0251")],
                  permits=[perm("XX0990003")]) == {"XX0990003": None}


@pytest.mark.parametrize("rows, components, sics, naicss, verdict", [
    ([perm("XX0990011", "GPC", "XXR990000"), perm("XXR990000", "NGP", name="Construction General Permit")], [],
     [sic("XX0990011", "0251")], [], FP.COVERAGE_OTHER),
    ([perm("XX0990012")], [comp("XX0990012", "SWC")], [sic("XX0990012", "0213")], [], FP.STORMWATER),
    ([perm("XX0990013")], [comp("XX0990013", "SWI")], [sic("XX0990013", "0211")], [], FP.STORMWATER),
    ([perm("PAD990014")], [], [], [naics("PAD990014", "112320")], FP.CONSTRUCTION),
    ([perm("XX0990015", fti="POTW")], [], [sic("XX0990015", "0241")], [], FP.POTW_WORDS),
    ([perm("XX0990016")], [], [sic("XX0990016", "0921")], [naics("XX0990016", "112990")], FP.AQUATIC),
    ([perm("XX0990017")], [], [sic("XX0990017", "0254")], [naics("XX0990017", "112340")], FP.HATCHERY),
    ([perm("XX0990018")], [], [sic("XX0990018", "0211", "N"), sic("XX0990018", "2011")], [], FP.NOT_PRIMARY),
    ([perm("XX0990019", version="1")], [], [sic("XX0990019", "0241")], [], FP.NO_CURRENT),
])
def test_a_livestock_coded_permit_left_out_by_each_rule(rows, components, sics, naicss, verdict):
    n = rows[0]["EXTERNAL_PERMIT_NMBR"]
    assert decide(components, sics, naicss, rows)[n] == verdict


def test_the_verdicts_are_fixed_words():
    assert FP.STORMWATER == "stormwater permits (livestock code only)"
    assert FP.CONSTRUCTION == "permits of a construction stormwater series (livestock code only)"
    assert FP.POTW_WORDS == "public sewage plants (livestock code only)"
    assert FP.AQUATIC == "fish and other aquatic animal operations (livestock code only)"
    assert FP.HATCHERY == "hatcheries (livestock code only)"
    assert FP.NOT_PRIMARY == "permits whose primary industry code is not a livestock code (livestock code only)"
    assert FP.NO_CURRENT == "permits with no current version (livestock code only)"
    assert FP.NOT_A_FARM == "permits EPA's file names as another kind of business (livestock code only)"
    assert FP.CONSTRUCTION_SERIES == ("PAD", "MSR10")


def test_the_order_of_the_rules_a_coverage_under_another_master_before_its_components():
    rows = [perm("XX0990021", "GPC", "XXR990000"), perm("XXR990000", "NGP", name="Construction")]
    assert decide([comp("XX0990021", "SWC")], [sic("XX0990021", "0251")], [], rows) == {
        "XX0990021": FP.COVERAGE_OTHER}


def test_only_the_current_version_decides():
    rows = [perm("XX0990022", "NPD", version="1", fti="POTW"), perm("XX0990022", "NPD", version="0")]
    assert decide(sics=[sic("XX0990022", "0213")], permits=rows) == {"XX0990022": None}


# ------------------------------------------------------------------ rule 4: classes

@pytest.mark.parametrize("kind, master_kind, expected", [
    ("NPD", None, ("npdes", None)),
    ("GPC", "NGP", ("npdes", None)),
    ("GPC", "SNN", ("state", "coverages under a state-issued master general permit (Non-NPDES)")),
    ("SIN", None, ("state", "permits whose type is not an NPDES permit: Individual State Issued Permit (Non-NPDES)")),
    ("UFT", None, ("unpermitted", "permits whose type is not an NPDES permit: Unpermitted Facility")),
    ("IIU", None, ("other", "permits whose type is not an NPDES permit: Individual IU Permit (Non-NPDES)")),
    ("APR", None, ("other", "permits whose type is not an NPDES permit: Associated Permit Record")),
    ("NGP", None, ("master", "master general permits (not an operation)")),
    ("SNN", None, ("master", "master general permits (not an operation)")),
])
def test_each_type_gives_its_class(kind, master_kind, expected):
    assert FP.permit_class(perm("XX0990031", kind), master_kind) == expected


def test_classify_gives_every_candidate_a_class_and_every_left_out_number_its_verdict():
    rows = [perm("XXG990000", "SNN", name="Example ECL CAFO"), perm("XX0990041", "GPC", "XXG990000"),
            perm("XX0990042", "UFT"), perm("XX0990043"), perm("PAD990044"), perm("XX0990045", "SIN")]
    c = classes([comp("XXG990000"), comp("XX0990042")], [sic("XX0990043", "0213"), sic("PAD990044", "0213"),
                                                         sic("XX0990045", "0241")], [], rows)
    assert c == {"XXG990000": ("master", "master general permits (not an operation)"),
                 "XX0990041": ("state", "coverages under a state-issued master general permit (Non-NPDES)"),
                 "XX0990042": ("unpermitted", "permits whose type is not an NPDES permit: Unpermitted Facility"),
                 "XX0990043": ("npdes", None),
                 "PAD990044": ("out", FP.CONSTRUCTION),
                 "XX0990045": ("state", "permits whose type is not an NPDES permit: Individual State Issued Permit "
                                        "(Non-NPDES)")}


def test_a_cafo_number_with_no_current_version_is_out_in_classify():
    assert classes([comp("XX0990051")], permits=[perm("XX0990051", version="2")]) == {
        "XX0990051": ("out", "permits with no current version")}


# ------------------------------------------------------------------ the rows a reader keeps

def test_keep_permit_chooses_the_candidates_the_coverages_that_may_count_and_every_master(monkeypatch):
    monkeypatch.setattr(FP, "FARM_MASTERS", frozenset({"XXG990009"}))
    codes = FP.industry_codes([sic("XX0990061", "0241")], [])
    sel = FP.Selection([comp("XX0990062"), comp("XXG990008")], codes)
    assert sel.keep_permit(perm("XX0990061"))                         # coded
    assert sel.keep_permit(perm("XX0990062"))                         # CAF
    assert sel.keep_permit(perm("XX0990063", "GPC", "XXG990008"))     # under a master with the component
    assert sel.keep_permit(perm("XX0990064", "GPC", "XXG990009"))     # under a master in the table
    assert sel.keep_permit(perm("XXR990000", "NGP"))                  # every master's row (its name and type)
    assert not sel.keep_permit(perm("XX0990065", "GPC", "XXR990000"))
    assert not sel.keep_permit(perm("XX0990066"))


# ------------------------------------------------------------------ the tables as measured

def test_the_general_permits_for_feeding_operations_without_the_component_are_these():
    assert FP.FARM_MASTERS == {"MIG010000", "MIG019000", "MIG440000", "GAG810000", "CAG018001", "CAG017001",
                               "COA931000", "COA934000", "COG930000", "MSG220000", "TNG440000", "MSG200000"}


def test_the_permits_named_as_another_business_are_these():
    assert FP.NOT_FARMS == {"NE0052361", "NM0021385", "NM0021580", "IL0063487", "OH0142221", "WA0031496",
                            "PAG053507", "PAG053519", "PAG053523", "PAG053564", "NE0122955", "TX0126845",
                            "VA0088382", "NY0268992", "HI0020656", "TX0130176", "KY0076139", "NM0025453",
                            "WI0062308", "PA0267139", "LAU004016"}


def test_a_permit_named_as_another_business_is_out_whatever_its_primary_code(monkeypatch):
    rows, sics = [perm("XX0990071")], [sic("XX0990071", "0211")]
    assert decide(sics=sics, permits=rows) == {"XX0990071": None}
    monkeypatch.setattr(FP, "NOT_FARMS", frozenset({"XX0990071"}))
    assert decide(sics=sics, permits=rows) == {"XX0990071": FP.NOT_A_FARM}
    # the table never takes out a permit with the CAFO component
    assert decide([comp("XX0990071")], sics, permits=rows) == {"XX0990071": None}


def test_an_unpermitted_facility_record_in_the_table_is_out_before_its_codes_are_read(monkeypatch):
    monkeypatch.setattr(FP, "NOT_FARMS", frozenset({"XXU990072"}))
    rows, sics = [perm("XXU990072", "UFT")], [sic("XXU990072", "0272", "N")]
    assert decide(sics=sics, permits=rows) == {"XXU990072": FP.NOT_A_FARM}
    assert classes(sics=sics, permits=rows) == {"XXU990072": ("out", FP.NOT_A_FARM)}


def test_mississippis_construction_series_is_out():
    assert decide(sics=[sic("MSR109901", "0213")], permits=[perm("MSR109901")]) == {"MSR109901": FP.CONSTRUCTION}


# ------------------------------------------------------------------ the row's type in rules 2 and 3

def test_rule_two_takes_a_coverage_only():
    """An individual permit that carries a master's number is not a coverage under it."""
    rows = [perm("XXG990000", "NGP", name="Example Animal Feeding Operations"), perm("XX0990081", "NPD", "XXG990000")]
    assert decide([comp("XXG990000")], permits=rows) == {"XXG990000": None}
    assert decide([comp("XXG990000")], [sic("XX0990081", "0241")], permits=rows) == {"XXG990000": None,
                                                                                    "XX0990081": None}


def test_a_coverage_under_another_master_means_a_coverage_row():
    rows = [perm("XXR990000", "NGP", name="Construction"), perm("XX0990082", "NPD", "XXR990000")]
    assert decide(sics=[sic("XX0990082", "0213")], permits=rows) == {"XX0990082": None}


# ------------------------------------------------------------------ primary codes (the second pass)

def test_a_primary_code_of_another_industry_takes_out_a_livestock_code_that_is_not_primary():
    rows = [perm("XX0990091")]
    assert decide(sics=[sic("XX0990091", "0211", "N"), sic("XX0990091", "2015", "Y")], permits=rows) == {
        "XX0990091": FP.NOT_PRIMARY}
    assert decide(sics=[sic("XX0990091", "0211", "N")], naicss=[naics("XX0990091", "311615", "Y")],
                  permits=rows) == {"XX0990091": FP.NOT_PRIMARY}
    # a hatchery code as the primary code, a livestock code beside it
    assert decide(sics=[sic("XX0990091", "0254", "Y"), sic("XX0990091", "0251", "N")], permits=rows) == {
        "XX0990091": FP.NOT_PRIMARY}


@pytest.mark.parametrize("flag", ["N", ""])
def test_a_livestock_code_with_no_primary_code_in_the_file_is_kept(flag):
    """EPA's file names no primary code for the permit: its one code decides."""
    assert decide(sics=[sic("XX0990092", "0213", flag)], permits=[perm("XX0990092")]) == {"XX0990092": None}
    # a code of another industry that is not primary changes nothing
    assert decide(sics=[sic("XX0990092", "0213", flag), sic("XX0990092", "5191", "N")],
                  permits=[perm("XX0990092")]) == {"XX0990092": None}


def test_the_second_pass_keeps_only_other_primary_rows_of_the_numbers_found():
    keep = FP.keep_other_primary("SIC", frozenset({"XX0990093"}))
    assert keep(sic("XX0990093", "2015", "Y"))
    assert not keep(sic("XX0990093", "2015", "N")) and not keep(sic("XX0990094", "2015", "Y"))
    assert not keep(sic("XX0990093", "0211", "Y"))      # a code of a kind here is the first pass's
    assert FP.keep_other_primary("NAICS", frozenset({"XX0990093"}))(naics("XX0990093", "311615", "Y"))


# ------------------------------------------------------------------ classify as the listing reads

def test_classify_fails_on_a_type_outside_epas_table_and_leaves_out_a_number_outside_the_pattern():
    with pytest.raises(FP.UnknownType):
        classes([comp("XX0990101")], permits=[perm("XX0990101", "ZZZ")])
    with pytest.raises(FP.UnknownType):
        classes([comp("XX0990101")], permits=[perm("XX0990101"), perm("XX0990101", "ZZZ", version="1")])
    assert classes([comp("XX09901")], permits=[perm("XX09901")]) == {"XX09901": ("out", FP.KEY_WORDS)}
