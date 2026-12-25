"""Nebraska's records take the program id, its status and the animal kinds from the department's facilities service
(operations/ne_dwee_lwc.py: FACILITIES, join). Invented rows in the service's own columns and value forms
(fixtures/operations/ne-facilities-rows.json; the layer description is cut to its field names, types and aliases);
every name, number, address, telephone number and host in them is invented. Expected mappings are written out here,
never read from the reader's own tables.
Run from pipeline/: python -m pytest tests/test_operations_ne_facilities.py -q
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from operations import base, ne_dwee_lwc as NE
from operations.schema import check_operation
from test_operations_second_a import (AT, NE_FAC_LAYER, NE_FAC_ROWS, NE_LAYER, NE_ROWS, Layer, asked, ne_facilities,
                                      program_rows, response, run)

ROOT = Path(__file__).resolve().parents[2]
LATER = "2026-12-29T07:41:00Z"
# the service's columns the reader may ask for, and every other column of the fixture (never asked for, never kept)
ASKED = {"OBJECTID", "FacilityID", "Program", "ProgramID", "ProgramStatus", "ProgramInterests"}
NEVER = ("Example Owner Name", "1 Example Mail Road", "Mailtown", "68999-0002", "Example Contact", "555-555-0104",
         "Example directions", "docs.example.org", "Example NRD", "Example Person", "Example boiler", "99-AIR-0001")


def lwc_rows():
    return asked(NE_ROWS, NE, "OID")


def fac(rows=None):
    """The service's rows as it answers the reader's query: the LWC program only, the columns asked for only."""
    rows = NE_FAC_ROWS if rows is None else rows
    return [{k: a[k] for k in ASKED} for a in rows if a["Program"] == NE.PROGRAM]


def joined(lwc=None, rows=None):
    recs, _dropped, notes, _withheld = NE.build(copy.deepcopy(lwc_rows() if lwc is None else lwc), AT)
    out, tally = NE.join(recs, copy.deepcopy(fac() if rows is None else rows))
    return {r["source_key"]: r for r in base.check_records(out)}, tally, notes


def with_fac(oid, **change):
    return [dict(a, **change) if a["OBJECTID"] == oid else a for a in fac()]


def web(**kw):
    """The LWC layer (pages of four) and the facilities service, each from its fixture."""
    return Layer(NE_ROWS, NE_LAYER, page=4, facilities=kw.pop("facilities", None) or ne_facilities(**kw))


# ------------------------------------------------------------------ the program id and its status: a permit or an id

def pid(number, status="Active"):
    """A program id that is no federal permit number, as the record carries it: an id under the service's label."""
    return {"label": "Program ID", "number": number, "kind_as_written": "LWC",
            **({"status_as_written": status} if status is not None else {})}


def entries(r):
    return r["permits"] + r.get("ids_as_written", [])


def test_each_distinct_program_id_is_a_permit_when_it_is_a_federal_number_and_else_an_id_under_the_services_label():
    r = joined()[0]
    assert r["99002"]["permits"] == [{"number": "NEG099002", "kind_as_written": "LWC", "status_as_written": "Active"}]
    assert r["99002"]["ids_as_written"] == [pid("99-1002"), pid("99-1003", "Inactive")]
    assert r["99001"]["permits"] == [{"number": "NE0999001", "kind_as_written": "LWC", "status_as_written": "Inactive"}]
    assert r["99001"]["ids_as_written"] == [pid("99-1001")]
    assert r["99005"]["permits"] == [] and r["99005"]["ids_as_written"] == [pid("99-1005")]
    assert r["999"]["permits"] == [] and r["999"]["ids_as_written"] == [pid("9-101", "Inactive")]
    # no permit entry carries a program id of the department's own form
    for rec in r.values():
        assert all(NE.NPDES.fullmatch(p["number"]) for p in rec["permits"]), rec["source_key"]
        check_operation(rec)


def test_the_program_id_keeps_its_text_without_the_services_trailing_blank():
    assert all(a["ProgramID"].endswith(" ") for a in fac() if a["ProgramID"])      # as the service writes them
    nums = [p["number"] for r in joined()[0].values() for p in entries(r)]
    assert nums and all(n == n.strip() for n in nums)


def test_the_records_own_status_stays_the_lwc_layers():
    lwc = {a["FACILITY_ID"]: a["ACTIVITY_STATUS"] for a in NE_ROWS}
    assert (lwc[99001], lwc[99005]) == ("Active", "Inactive")
    # every program row of 99001 Inactive: the record stays Active, in force
    rows = [dict(a, ProgramStatus="Inactive") if a["FacilityID"] == 99001 else a for a in fac()]
    r = joined(rows=rows)[0]["99001"]
    assert (r["status_as_written"], r["norm"]["status"]) == ("Active", "in_force")
    assert {p["status_as_written"] for p in entries(r)} == {"Inactive"}
    # 99005's one program row Active: the record stays Inactive, not in force
    r = joined()[0]["99005"]
    assert (r["status_as_written"], r["norm"]["status"]) == ("Inactive", "not_in_force")
    assert r["ids_as_written"][0]["status_as_written"] == "Active"


def test_two_rows_of_one_program_id_that_disagree_on_the_status_give_that_entry_no_status_counted():
    r, tally, _ = joined()
    assert r["99003"]["permits"] == [] and r["99003"]["ids_as_written"] == [pid("99-1004", None)]
    assert tally[NE.FAC_STATUS_DISAGREES] == 1
    # the same two rows agreeing: one id with the status
    r, tally, _ = joined(rows=with_fac(19, ProgramStatus="Active"))
    assert r["99003"]["ids_as_written"] == [pid("99-1004")]
    assert NE.FAC_STATUS_DISAGREES not in tally
    # a federal number's rows disagreeing: its permit entry has no status
    r, tally, _ = joined(rows=with_fac(19, ProgramID="NE0999003 ", ProgramStatus="Inactive"))
    assert {p["number"]: p["status_as_written"] for p in r["99003"]["permits"]}.get("NE0999003") == "Inactive"


def test_a_program_id_with_no_digit_is_no_permit_number_and_is_counted():
    r, tally, _ = joined()
    assert "NPDES GENERAL PERMIT" not in json.dumps(r) and tally[NE.FAC_WORD_ID] == 1
    for word in ("GENERAL OPEN LOT ", "NOTIFICATIONS ", "NPDES GENERAL PREMIT "):
        r, tally, _ = joined(rows=with_fac(20, ProgramID=word))
        assert entries(r["99005"]) == [] and tally[NE.FAC_WORD_ID] == 2
    # a number with letters in it is a number
    r = joined(rows=with_fac(20, ProgramID="10-102B "))[0]
    assert r["99005"]["ids_as_written"][0]["number"] == "10-102B"


def test_a_row_with_no_program_id_gives_no_entry_and_is_counted():
    r, tally, _ = joined(rows=with_fac(20, ProgramID=None))
    assert entries(r["99005"]) == [] and tally[NE.FAC_NO_PROGRAM_ID] == 1


def test_federal_numbers_are_kept_in_link_ids_one_as_text_several_as_a_list():
    r, tally, _ = joined()
    assert r["99001"]["link_ids"] == {"npdes_permit": "NE0999001"}
    assert r["99002"]["link_ids"] == {"npdes_permit": "NEG099002"}
    assert r["99003"]["link_ids"] == {} and r["99004"]["link_ids"] == {}
    assert tally[NE.FAC_NPDES] == 2
    r = joined(rows=with_fac(17, ProgramID="NE0999017 "))[0]
    assert r["99002"]["link_ids"] == {"npdes_permit": ["NE0999017", "NEG099002"]}
    # a number not in the federal form (the letter O for a zero; eight digits) is an id and no federal number
    for v in ("NEO999001 ", "NE09990011 ", "NE099901 "):
        r = joined(rows=with_fac(12, ProgramID=v))[0]
        assert r["99001"]["link_ids"] == {} and r["99001"]["permits"] == []
        assert v.strip() in [e["number"] for e in r["99001"]["ids_as_written"]]


def test_a_facility_id_without_a_row_keeps_no_permit_and_rows_of_another_id_are_counted_not_used():
    r, tally, _ = joined()
    assert entries(r["99004"]) == [] and r["99004"]["animals_as_written"] == []
    assert tally[NE.FAC_UNMATCHED] == 1 and tally[NE.FAC_MATCHED] == 5
    assert tally[NE.FAC_OTHER_ID] == 1 and tally[NE.FAC_NO_ID] == 1                  # 88888; a row with no id
    assert "88-8888" not in json.dumps(r) and "77-7777" not in json.dumps(r)


def test_rows_of_a_withheld_or_set_aside_facility_are_never_joined():
    lwc = lwc_rows()
    a = next(x for x in lwc if x["FACILITY_ID"] == 99002)
    r, tally, _ = joined(lwc=lwc + [dict(a, OID=60, ACTIVITY_STATUS="Inactive")])
    assert "99002" not in r and tally[NE.FAC_OTHER_ID] == 1 + 3
    assert "99-1002" not in json.dumps(r)


def test_a_row_of_another_program_fails_the_read():
    rows = [{k: a[k] for k in ASKED} for a in NE_FAC_ROWS]           # the AIR row among them
    with pytest.raises(base.ReadError) as e:
        joined(rows=rows)
    assert e.value.kind == "malformed"


@pytest.mark.parametrize("col,value", [("FacilityID", "99001"), ("ProgramID", 99), ("ProgramStatus", 1),
                                       ("ProgramInterests", ["Swine"])])
def test_a_retyped_column_of_the_service_fails_the_read(col, value):
    with pytest.raises(base.ReadError) as e:
        joined(rows=with_fac(11, **{col: value}))
    assert e.value.kind == "columns"


def test_a_column_of_the_service_missing_fails_the_read():
    rows = [{k: v for k, v in a.items() if k != "ProgramStatus"} for a in fac()]
    with pytest.raises(base.ReadError) as e:
        joined(rows=rows)
    assert e.value.kind == "columns"


def test_a_value_that_reads_as_a_contact_is_left_out_and_counted():
    r, tally, _ = joined(rows=with_fac(20, ProgramID="402-555-0101 "))
    assert entries(r["99005"]) == [] and tally[NE.FAC_CONTACT] == 1
    r, tally, _ = joined(rows=with_fac(20, ProgramStatus="call 555-0101"))
    assert r["99005"]["ids_as_written"] == [pid("99-1005", None)]
    assert tally[NE.FAC_CONTACT] == 1 and "555-0101" not in json.dumps(r)


# ------------------------------------------------------------------ the animal kinds

def test_program_interests_are_animal_entries_with_the_fields_alias_a_kind_and_no_count():
    r = joined()[0]
    assert r["99001"]["animals_as_written"] == [{"label": "Program Interests", "kind": "Feeder Cattle", "count": None}]
    assert r["99003"]["animals_as_written"] == [{"label": "Program Interests", "kind": "Cattle", "count": None}]
    assert {f["name"]: f["alias"] for f in NE_FAC_LAYER["fields"]}["ProgramInterests"] == "Program Interests"


def test_a_cell_naming_several_kinds_is_one_entry_as_written_never_split():
    kinds = [a["kind"] for a in joined()[0]["99002"]["animals_as_written"]]
    assert kinds == ["Swine", "Swine & Weaned Pigs"]
    for value in ("Feeder Cattle, Swine,& W. Pigs", "cattle and swine", "Swine &/or Weaned Pigs", "Cow/Calf Pairs",
                  "beef cows/sheep & goats,horses", "swine; weaned pigs; cattle", "Beef - Cow/Calf"):
        r = joined(rows=with_fac(20, ProgramInterests=value))[0]
        assert r["99005"]["animals_as_written"] == [{"label": "Program Interests", "kind": value, "count": None}]


def test_kinds_that_differ_only_in_letter_case_or_blanks_are_one_entry():
    # "Swine" and "swine" at 99002: one entry, the first in sorted order
    kinds = [a["kind"] for a in joined()[0]["99002"]["animals_as_written"]]
    assert kinds.count("Swine") == 1 and "swine" not in kinds
    rows = with_fac(18, ProgramInterests="Feeder  Cattle")
    rows = [dict(a, ProgramInterests="feeder cattle") if a["OBJECTID"] == 19 else a for a in rows]
    assert [a["kind"] for a in joined(rows=rows)[0]["99003"]["animals_as_written"]] == ["Feeder  Cattle"]


@pytest.mark.parametrize("value", [
    "NPDES General Permit", "NPDES - Exempt", "Feeder Cattle - NPDES Indiv.", "Never Built", "Swine - <300 permitted",
    "2 Horses & 14 Cow/Calf", "Swine >55 lbs.", "Feeder Cattle - no livestock", "Merged into IIS# 99999",
    "Also Example Person #99001", "Renter; #99999 Example Person", "Feeder Cattle (Includes 99999)",
    "Swine also IIS 99999", "assorted livestock", "Hog buying", "Class I Swine", "Large Animals", "swinee", "Feedlot",
    "W.", "and", "Swine?", "Cattle - Small AFO", "Example Farm Swine"])
def test_a_value_that_is_not_only_animal_kinds_is_left_out_and_counted(value):
    r, tally, _ = joined(rows=with_fac(20, ProgramInterests=value))
    assert r["99005"]["animals_as_written"] == [] and tally[NE.FAC_NOT_KINDS] == 4      # with the fixture's three
    assert value not in json.dumps(r)


@pytest.mark.parametrize("value", ["Feeder", "Nursery", "Pairs", "Weaned", "Laying", "Feeder and Nursery", "W.",
                                   "W. Angus", "W. Example", "Angus", "W Pigs Example", "Example W. Pigs",
                                   "W. Cattle", "W Pigs", "Pigs W."])
def test_a_word_for_a_kind_alone_or_a_name_shaped_value_is_no_animal(value):
    r, tally, _ = joined(rows=with_fac(20, ProgramInterests=value))
    assert r["99005"]["animals_as_written"] == [] and tally[NE.FAC_NOT_KINDS] == 4


@pytest.mark.parametrize("value", ["Feeder Cattle, Swine,& W. Pigs", "Swine,W. Pigs, & Feeder Cattle",
                                   "Feeder Cattle,Swine,& W.Pigs", "Dairy", "Beef", "Swine & nursery",
                                   "Laying Hens & Pullets", "Cow/Calf Pairs"])
def test_a_word_for_a_kind_beside_an_animal_and_the_short_form_for_weaned_pigs_are_read(value):
    r = joined(rows=with_fac(20, ProgramInterests=value))[0]
    assert r["99005"]["animals_as_written"] == [{"label": "Program Interests", "kind": value, "count": None}]


def test_a_blank_interest_is_no_entry_and_not_counted():
    r, tally, _ = joined(rows=with_fac(15, ProgramInterests="   "))
    assert [a["kind"] for a in r["99002"]["animals_as_written"]] == ["Swine"]
    assert tally[NE.FAC_NOT_KINDS] == 3


def test_the_family_stays_not_stated_and_the_class_the_layers():
    r = joined()[0]
    assert {x["norm"]["family"] for x in r.values()} == {"not_stated"}
    assert r["99001"]["norm"]["class_as_listed"] == "Large"


def test_no_record_has_a_link_and_the_source_says_why():
    r = joined()[0]
    assert {x["record_url"] for x in r.values()} == {None}
    text = (ROOT / "data" / "sources" / "ne-dwee-lwc.yaml").read_text()
    assert "script shell" in text and "record_url" in NE.__doc__ and "AllFacilityDocuments" not in NE.FAC_COLUMNS


def test_the_join_is_independent_of_row_order_and_never_changes_a_record_given():
    recs, *_ = NE.build(lwc_rows(), AT)
    before = copy.deepcopy(recs)
    one, t1 = NE.join(recs, fac())
    two, t2 = NE.join(list(reversed(recs)), list(reversed(fac())))
    key = lambda out: sorted(out, key=lambda r: r["operation_id"])
    assert key(one) == key(two) and t1 == t2 and recs == before


def test_every_joined_record_keeps_every_key_in_order_and_passes_the_check():
    from operations.schema import KEYS
    recs, *_ = NE.build(lwc_rows(), AT)
    for r in NE.join(recs, fac())[0]:
        check_operation(r)
        assert [k for k in KEYS if k in r] == list(r)


# ------------------------------------------------------------------ the run

def test_the_service_is_read_after_the_lwc_layer_its_lwc_rows_only_and_the_columns_asked_for_only(tmp_path):
    lwc = Layer(NE_ROWS, NE_LAYER, page=4, facilities=(svc := ne_facilities()))
    e = run(NE, lwc, tmp_path)
    assert e["failure"] is None and e["last_good"]["count"] == 6
    assert len(lwc.calls) == 4 and len(svc.calls) == 3                 # description, count and one page each
    assert all(u.startswith(NE.LAYER) for u in lwc.calls) and all(u.startswith(NE.FACILITIES) for u in svc.calls)
    assert e["last_run"]["requests"] == 7
    q = [{k: v[0] for k, v in parse_qs(urlsplit(u).query).items()} for u in svc.calls[1:]]
    assert q[0]["where"] == "Program = 'LWC'" and q[0]["returnCountOnly"] == "true"
    assert q[1]["where"] == "Program = 'LWC'" and set(q[1]["outFields"].split(",")) == ASKED
    text = (tmp_path / "ne-dwee-lwc.json").read_text()
    for d in NEVER:
        assert d not in text, d
    saved = {r["source_key"]: r for r in json.loads(text)["operations"]}
    assert saved["99002"]["permits"][0]["number"] == "NEG099002"
    assert [e["number"] for e in saved["99002"]["ids_as_written"]] == ["99-1002", "99-1003"]


def test_the_lwc_layer_is_read_whole_before_the_service_is_asked_for_anything(tmp_path):
    svc = ne_facilities()

    class Short(Layer):
        def __call__(self, url, **kw):
            r = super().__call__(url, **kw)
            if url.startswith(NE.LAYER) and "resultOffset=4" in url:
                d = json.loads(r.content)
                d["features"] = d["features"][:-1]
                return response(url, d)
            return r
    e = run(NE, Short(NE_ROWS, NE_LAYER, page=4, facilities=svc), tmp_path)
    assert e["failure"]["kind"] == "page_short" and svc.calls == []


@pytest.mark.parametrize("fault,kind", [("count", "count_mismatch"), ("short", "page_short"), ("refused", "refused"),
                                        ("columns", "columns"), ("error", "refused"), ("other", "malformed")])
def test_a_fault_of_the_service_fails_the_read_and_keeps_the_last_good(tmp_path, fault, kind):
    good = run(NE, web(), tmp_path)
    assert good["failure"] is None

    class Faulty(Layer):
        def __call__(self, url, **kw):
            q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
            if fault == "count" and q.get("returnCountOnly") == "true":
                return response(url, {"count": 5})          # fewer than the rows the page answers
            if fault == "refused" and "/query" in url:
                return response(url, {}, status=403)
            if fault == "error" and "/query" in url:
                return response(url, {"error": {"code": 400}})
            r = super().__call__(url, **kw)
            if "/query" in url and q.get("returnCountOnly") != "true":
                d = json.loads(r.content)
                if fault == "short":
                    d["features"] = d["features"][:-1]
                if fault == "columns":
                    d["fields"] = [f for f in d["fields"] if f["name"] != "ProgramID"]
                return response(url, d)
            return r
    # "other": a service that ignores the clause and answers every program's rows (the AIR row among them)
    svc = Faulty(NE_FAC_ROWS, NE_FAC_LAYER, where=None if fault == "other" else program_rows, facilities=False)
    e = run(NE, Layer(NE_ROWS, NE_LAYER, page=4, facilities=svc), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_good"] == good["last_good"]
    assert e["last_run"]["outcome"] == "failed"


def test_a_service_that_does_not_answer_fails_the_read_after_one_more_try(tmp_path):
    good = run(NE, web(), tmp_path)
    calls = []

    class Down(Layer):
        def __call__(self, url, **kw):
            calls.append(url)
            return response(url, {}, status=503)
    e = run(NE, Layer(NE_ROWS, NE_LAYER, page=4, facilities=Down(NE_FAC_ROWS, NE_FAC_LAYER, facilities=False)),
            tmp_path, LATER)
    assert e["failure"]["kind"] == "server_error" and e["last_good"] == good["last_good"]
    assert len(calls) == 2 and e["last_run"]["asked_twice"] == 1         # the description, asked once more


def test_the_log_line_carries_the_joins_counts_and_no_value_of_a_row(tmp_path):
    e = run(NE, web(), tmp_path)
    line = base.log_line(e)
    assert "facilities service rows read (program LWC) 12" in line
    assert "operations with a program row in the facilities service 5" in line
    assert "program interests that are not only animal kinds (left out) 3" in line
    for word in ("99-1001", "NE0999001", "Feeder Cattle", "Swine", "Example", "NPDES GENERAL", "88888"):
        assert word not in line, word
    assert set(e["last_run"]["notes"]) <= set(NE.JOIN_NOTES) | {base.CONTACT_NOTE}


@pytest.mark.parametrize("field,alias", [("ProgramInterests", "Animal categories"), ("ProgramInterests", None),
                                         ("ProgramInterests", "Program interests"), ("ProgramID", "Permit Number"),
                                         ("ProgramID", None), ("ProgramID", "Program Id")])
def test_a_changed_label_for_the_program_interests_or_ids_fails_the_read_and_keeps_the_last_good(tmp_path, field,
                                                                                                alias):
    good = run(NE, web(), tmp_path)
    assert good["failure"] is None
    layer = copy.deepcopy(NE_FAC_LAYER)
    for f in layer["fields"]:
        if f["name"] == field:
            f["alias"] = alias
    svc = Layer(NE_FAC_ROWS, layer, where=program_rows, facilities=False)
    e = run(NE, Layer(NE_ROWS, NE_LAYER, page=4, facilities=svc), tmp_path, LATER)
    assert e["failure"]["kind"] == "columns" and e["last_good"] == good["last_good"]
    assert len(svc.calls) == 1                                         # the description only


def test_a_withheld_facility_names_its_number_alone_and_no_value_of_the_service(tmp_path):
    rows = NE_ROWS + [dict(next(a for a in NE_ROWS if a["FACILITY_ID"] == 99002), OID=60, ACTIVITY_STATUS="Inactive")]
    e = run(NE, Layer(rows, NE_LAYER, page=4, facilities=ne_facilities()), tmp_path)
    line = base.log_line(e)
    assert e["failure"] is None and "keys withheld (rows disagree) 99002" in line
    for word in ("99-1002", "99-1003", "NEG099002", "Swine", "Weaned", "Example"):
        assert word not in line, word
    assert "99-1002" not in (tmp_path / "ne-dwee-lwc.json").read_text()


def test_the_reader_is_at_version_4_and_a_saved_read_of_version_3_stays_exportable():
    from export import operations as OPS
    assert NE.VERSION == 4 and NE.SOURCE_ID not in OPS.MIN_SAVED_VERSION


def test_the_source_file_says_what_the_service_gives_and_leaves_out():
    import yaml
    text = (ROOT / "data" / "sources" / "ne-dwee-lwc.yaml").read_text()
    reg = yaml.safe_load(text)
    assert reg["url"] == NE.LAYER and NE.FACILITIES in text and reg["checked"] == "2026-12-23"
    flat = re.sub(r"\s*\n#\s*", " ", text)
    for words in ("Program Interests", "no one separator", "people's names", "holds no digit"):
        assert words in flat, words
    assert "gives no animal kind, head count or permit" not in reg["description"]


def test_the_reader_and_its_source_file_state_the_services_behaviour_only():
    from test_operations_fourth_c import HOME_PATH, MACHINE, PRIVATE
    for path in (ROOT / "pipeline" / "operations" / "ne_dwee_lwc.py", ROOT / "data" / "sources" / "ne-dwee-lwc.yaml"):
        text = path.read_text().replace("machine_readable", "")
        for rule in (MACHINE, PRIVATE, HOME_PATH):
            assert not rule.search(text), (path.name, rule.search(text).group(0))
