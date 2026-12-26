"""EPA's ICIS-NPDES permit file reader (the permits with the CAFO component), on invented rows in the three members'
own columns and value forms (fixtures/operations/epa-icis-*.csv), packed here into a ZIP archive and served by range
requests the way EPA's host answers them. Every name, place, number, telephone number and permit number in them is
invented. Expected mappings are written out here, never read from the reader's own tables.

The shared record check's boxes (operations.schema.STATE_BOX) cover every jurisdiction this national file holds.
Run from pipeline/: python -m pytest tests/test_operations_epa.py -q
"""
from __future__ import annotations

import copy
import csv
import io
import json
import re
import zipfile
import zlib
from pathlib import Path

import pytest
import requests
from requests.structures import CaseInsensitiveDict

from operations import base, schema, us_epa_icis_cafo as EPA

FIX = Path(__file__).parent / "fixtures" / "operations"
AT = "2026-12-22T07:41:00Z"
MODIFIED = "Sun, 20 Dec 2026 20:34:43 GMT"
ETAG = '"5596c5e0-158d4a60"'
MEMBERS = {EPA.COMPONENTS: "epa-icis-components.csv", EPA.PERMITS: "epa-icis-permits.csv",
           EPA.FACILITIES: "epa-icis-facilities.csv", "NPDES_SICS.csv": "epa-icis-sics.csv",
           "NPDES_NAICS.csv": "epa-icis-naics.csv"}
# values the fixtures carry in columns the reader never reads, and contact-like text it must never keep
NEVER = ("c/o Example Owner", "00000-0000", "Example State Agency", "Example class", "999999999999 - Example Creek",
         "555-555-0101", "555-555-0102", "PO BOX 12", "Mailtown", "Rt 2 Box 7", "Ridgeton", "UNKNOWN", "TBD")


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def rows(name, columns):
    with open(FIX / MEMBERS[name], newline="", encoding="utf-8") as fh:
        return [{c: r[c] for c in columns} for r in csv.DictReader(fh)]


def fixture_rows():
    return (rows(EPA.COMPONENTS, EPA.COMPONENT_COLUMNS), rows(EPA.PERMITS, EPA.PERMIT_COLUMNS),
            rows(EPA.FACILITIES, (*EPA.FACILITY_COLUMNS, EPA.FACILITY_ZIP)))


def build(c=None, p=None, f=None):
    c0, p0, f0 = fixture_rows()
    recs, dropped, notes, withheld, states = EPA.build(copy.deepcopy(c if c is not None else c0),
                                                       copy.deepcopy(p if p is not None else p0),
                                                       copy.deepcopy(f if f is not None else f0), AT,
                                                       "2026-12-20T20:34:43Z")
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld, states


def archive(members=None, pad=0, stored=False) -> bytes:
    """A ZIP of the fixture members (and any others), with `pad` bytes of another member first."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED) as z:
        if pad:
            z.writestr("NPDES_INSPECTIONS.csv", bytes(range(256)) * (pad // 256), compress_type=zipfile.ZIP_STORED)
        for name, body in (members or {n: (FIX / f).read_bytes() for n, f in MEMBERS.items()}).items():
            z.writestr(name, body)
    return buf.getvalue()


class Host:
    """EPA's host as seen by range requests: 206 with Content-Range, the archive's ETag and Last-Modified; If-Match
    answered 412 when the ETag differs."""

    def __init__(self, data: bytes, etag=ETAG, modified=MODIFIED, status=None, cut=False):
        self.data, self.etag, self.modified, self.status, self.cut = data, etag, modified, status, cut
        self.calls = []

    def __call__(self, url, headers=None, **kw):
        h = dict(headers or {})
        self.calls.append(h)
        r = requests.Response()
        r.url = url
        size = len(self.data)
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", h.get("Range", ""))
        if h.get("If-Match") and h["If-Match"] != self.etag:
            r.status_code, r._content = 412, b""
        elif self.status:
            r.status_code, r._content = self.status, self.data
        else:
            a, b = m.groups()
            start, end = (max(size - int(b), 0), size - 1) if a == "" else (int(a), min(int(b), size - 1))
            body = self.data[start:end + 1]
            if self.cut:
                body = body[: len(body) // 2]
            r.status_code, r._content = 206, body
            r.headers = CaseInsensitiveDict({"Content-Range": f"bytes {start}-{end}/{size}", "ETag": self.etag,
                                             "Last-Modified": self.modified})
            r._content_consumed = True
            return r
        r._content_consumed = True
        r.headers = CaseInsensitiveDict({"ETag": self.etag, "Last-Modified": self.modified})
        return r


def ctx(host, cap=30):
    return base.Context(source_id=EPA.SOURCE_ID, read_at=AT, meter=base.Meter(cap), get=host, sleep=lambda s: None)


def read(host, **kw):
    c = ctx(host, **kw)
    probed = EPA.probe(c)
    return EPA.read(c, probed), c


# ------------------------------------------------------------------ records

def test_one_record_per_cafo_permit_and_the_count_check():
    recs, dropped, notes, withheld, _ = build()
    assert sorted(recs) == ["COG990003", "FLG990015", "KS0990017", "KSG990001", "MDG990011", "NE0990002",
                            "NYG990010", "OK0990004", "PRG990007", "TXG990005", "VAG990012", "WYG990006"]
    assert dropped == {"master general permits (not an operation)": 2,
                       "outside the fifty states, the District of Columbia and Puerto Rico": 1,
                       "permits whose rows disagree": 1,
                       "permits whose type is not an NPDES permit: Individual State Issued Permit (Non-NPDES)": 1,
                       "permits whose type is not an NPDES permit: Associated Permit Record": 1}
    assert withheld == ["PAG990009"]
    # KS0990017 is EPA's unpermitted facility record: a record, counted in the notes
    assert notes["operations without a federal discharge permit (EPA's unpermitted facility records)"] == 1
    # 18 distinct CAF permit numbers: 12 records + 6 accounted for; the stormwater permit is never read
    assert len(recs) + sum(dropped.values()) == 18
    assert "KSR990013" not in recs


def test_status_from_epa_codes_written_out():
    expected = {"KSG990001": ("Administratively Continued", "in_force"), "NE0990002": ("Effective", "in_force"),
                "COG990003": ("Expired", "not_in_force"), "OK0990004": (None, "not_stated"),
                "TXG990005": ("Terminated", "not_in_force"), "WYG990006": ("Effective", "in_force"),
                "PRG990007": ("Administratively Continued", "in_force"), "NYG990010": ("Pending", "not_in_force"),
                "MDG990011": ("Not Needed", "not_in_force"), "VAG990012": ("Retired", "not_in_force"),
                "FLG990015": ("Effective", "in_force"), "KS0990017": (None, "not_stated")}
    recs = build()[0]
    assert {k: (r["status_as_written"], r["norm"]["status"]) for k, r in recs.items()} == expected
    # every permit's line carries its status; the unpermitted facility record has no permit line
    assert {k: r["permits"][0].get("status_as_written") for k, r in recs.items() if r["permits"]} == {
        k: v[0] for k, v in expected.items() if k != "KS0990017"}


@pytest.mark.parametrize("kind", ["GPC", "NPD"])
def test_a_blank_status_code_is_not_stated_whatever_the_type_and_never_counted_not_in_force(kind):
    c, p, f = fixture_rows()
    p = [dict(x, PERMIT_STATUS_CODE="", PERMIT_TYPE_CODE=kind) if x["EXTERNAL_PERMIT_NMBR"] == "KSG990001" else x
         for x in p]
    recs, _d, _n, _w, states = build(p=p)
    r = recs["KSG990001"]
    assert r["norm"]["status"] == "not_stated" and r["status_as_written"] is None
    # Kansas also holds the fixtures' unpermitted facility record (KS0990017), not stated too
    assert states["KS"]["not_in_force"] == 0 and states["KS"]["not_stated"] == 2 and states["KS"]["in_force"] == 0


@pytest.mark.parametrize("kind", ["SIN", "IIU", "APR"])
def test_a_permit_whose_type_is_not_an_npdes_permit_is_left_out_and_counted_by_its_type(kind):
    """The site says of a record of EPA's file that it holds a federal discharge permit unless it is marked as an
    unpermitted facility record: NPDES types (NPD, GPC) and UFT are read as operations; any other type is left out and
    counted in EPA's words for the type."""
    c, p, f = fixture_rows()
    p = [dict(x, PERMIT_TYPE_CODE=kind) if x["EXTERNAL_PERMIT_NMBR"] == "NE0990002" else x for x in p]
    recs, dropped, *_ = build(p=p)
    assert "NE0990002" not in recs
    assert dropped[f"{EPA.NOT_FEDERAL}: {EPA.TYPE[kind]}"] == 1 + (kind in ("SIN", "APR"))
    assert all(r["permits"][0]["kind_as_written"] in ("NPDES Individual Permit", "General Permit Covered Facility")
               for r in recs.values() if not EPA.unpermitted(r))
    assert set(EPA.FEDERAL) == {"NPD", "GPC"} and EPA.VERSION == 7


UFT_FACILITY = {"NPDES_ID": "KS0990017", "FACILITY_UIN": "110099999017", "FACILITY_NAME": "Example Unpermitted Yard",
                "LOCATION_ADDRESS": "17 Example Road", "CITY": "Exampleton", "COUNTY_CODE": "KS998", "STATE_CODE": "KS",
                "GEOCODE_LATITUDE": "38.3", "GEOCODE_LONGITUDE": "-98.2", "ZIP": "00000-0000"}


def test_an_unpermitted_facility_record_is_a_record_marked_by_its_own_id_with_no_permit_line():
    """EPA's unpermitted facility record (UFT) of the farm permit set: name, address, town, county code and point by the
    same rules as any record; no permit line; EPA's type words as its type; no status; its number under its own link id,
    never under npdes_permit (it is not a permit number)."""
    c, p, f = fixture_rows()
    recs, dropped, notes, _w, states = build(f=f + [dict(UFT_FACILITY)])
    r = recs["KS0990017"]
    assert r["permits"] == [] and r["type_as_written"] == "Unpermitted Facility"
    assert r["status_as_written"] is None and r["norm"] == {"family": "not_stated", "status": "not_stated",
                                                           "class_as_listed": None}
    assert r["link_ids"] == {"unpermitted_facility": "KS0990017", "frs_id": "110099999017", "county_code": "KS998"}
    assert "npdes_permit" not in r["link_ids"] and EPA.permit_numbers(r) == []
    assert (r["name_as_written"], r["address_as_written"], r["address_basis"], r["town_as_written"]) == (
        "Example Unpermitted Yard", "17 Example Road", "location", "Exampleton")
    assert (r["lat"], r["lon"], r["point_basis"]) == (38.3, -98.2, "epa_facility")
    assert r["dates_as_written"] == {} and r["receiving_water_as_written"] is None
    assert EPA.unpermitted(r) and not any(EPA.unpermitted(x) for k, x in recs.items() if k != "KS0990017")
    assert notes[EPA.UNPERMITTED_NOTE] == 1
    assert not any("Unpermitted" in k for k in dropped)
    # never counted as not in force; counted as an unpermitted facility record of its state
    assert states["KS"]["not_in_force"] == 0 and states["KS"]["unpermitted"] == 1
    assert states["KS"]["unpermitted_with_point"] == 1


def test_an_unpermitted_facility_record_takes_the_type_words_from_the_table_and_its_dates_as_any_record():
    c, p, f = fixture_rows()
    p = [dict(x, ISSUE_DATE="03/04/2021") if x["EXTERNAL_PERMIT_NMBR"] == "KS0990017" else x for x in p]
    r = build(p=p, f=f + [dict(UFT_FACILITY)])[0]["KS0990017"]
    assert r["type_as_written"] == EPA.TYPE["UFT"] == "Unpermitted Facility"
    assert r["dates_as_written"] == {"Issue date": "2021-03-04"}


@pytest.mark.parametrize("code", ["EFF", "TRM", "ADC"])
def test_an_unpermitted_facility_record_with_a_status_code_is_left_out_and_counted(code):
    """A status code is a permit's; a UFT row that carries one is left out, counted, never worded."""
    c, p, f = fixture_rows()
    p = [dict(x, PERMIT_STATUS_CODE=code) if x["EXTERNAL_PERMIT_NMBR"] == "KS0990017" else x for x in p]
    recs, dropped, notes, *_ = build(p=p, f=f + [dict(UFT_FACILITY)])
    assert "KS0990017" not in recs and dropped[EPA.UNPERMITTED_WITH_STATUS] == 1
    assert EPA.UNPERMITTED_NOTE not in notes
    assert len(recs) + sum(dropped.values()) == 18


def test_an_unpermitted_facility_record_outside_the_jurisdictions_or_disagreeing_is_left_out_as_any_record():
    c, p, f = fixture_rows()
    recs, dropped, _n, withheld, _s = build(f=f + [dict(UFT_FACILITY), dict(UFT_FACILITY, GEOCODE_LATITUDE="38.4")])
    assert "KS0990017" not in recs and "KS0990017" in withheld
    recs, dropped, *_ = build(f=f + [dict(UFT_FACILITY, STATE_CODE="GU")])
    assert "KS0990017" not in recs
    assert dropped["outside the fifty states, the District of Columbia and Puerto Rico"] == 2


def test_the_mark_is_the_records_own_link_id_of_this_source():
    rec = build(f=fixture_rows()[2] + [dict(UFT_FACILITY)])[0]["KS0990017"]
    assert EPA.unpermitted(rec) and EPA.UNPERMITTED_ID == "unpermitted_facility"
    permit = build()[0]["KSG990001"]
    assert not EPA.unpermitted(permit)
    assert not EPA.unpermitted(dict(rec, source_id="xx-example-list"))          # another list's record
    assert not EPA.unpermitted(dict(rec, link_ids={"unpermitted_facility": "not a key"}))
    assert not EPA.unpermitted(dict(rec, link_ids={"npdes_permit": "KS0990017"}))
    assert not EPA.unpermitted(dict(rec, link_ids=["KS0990017"])) and not EPA.unpermitted(None)
    assert not EPA.unpermitted("KS0990017")


@pytest.mark.parametrize("address,town", [("(UNKNOWN ADDRESS)", "(UNKNOWN CITY)"), ("CONFIDENTIAL", "Exampleton")])
def test_epa_placeholders_in_parentheses_and_confidential_are_no_address(address, town):
    c, p, f = fixture_rows()
    f = [dict(x, LOCATION_ADDRESS=address, CITY=town) if x["NPDES_ID"] == "NE0990002" else x for x in f]
    r = build(f=f)[0]["NE0990002"]
    assert (r["address_as_written"], r["address_basis"]) == (None, None)
    assert r["town_as_written"] == (None if town.startswith("(") else town)


def test_a_permit_type_outside_the_table_stops_the_read():
    c, p, f = fixture_rows()
    p = [dict(x, PERMIT_TYPE_CODE="ZZQ") if x["EXTERNAL_PERMIT_NMBR"] == "NE0990002" else x for x in p]
    with pytest.raises(base.UnknownWord):
        build(p=p)


def test_the_current_version_decides_status_and_kind():
    """COG990003: version 0 is an expired general-permit coverage; its version 1 (older) was an effective individual
    permit. EPA: version 0 is the most recent or current version."""
    r = build()[0]["COG990003"]
    assert r["norm"]["status"] == "not_in_force" and r["status_as_written"] == "Expired"
    assert r["permits"] == [{"number": "COG990003", "kind_as_written": "General Permit Covered Facility",
                             "status_as_written": "Expired"}]
    assert r["dates_as_written"]["Effective date"] == "2015-05-01"
    assert build()[2]["earlier permit versions not kept"] == 3


def test_kind_words_from_the_permit_type_column():
    recs = {k: r for k, r in build()[0].items() if r["permits"]}      # the unpermitted facility record has no line
    kinds = {k: r["permits"][0]["kind_as_written"] for k, r in recs.items()}
    assert kinds["NE0990002"] == "NPDES Individual Permit"
    assert kinds["OK0990004"] == "NPDES Individual Permit"
    assert kinds["FLG990015"] == "General Permit Covered Facility"
    assert set(kinds.values()) == {"NPDES Individual Permit", "General Permit Covered Facility"}
    assert kinds["KSG990001"] == "General Permit Covered Facility"
    assert all(r["permits"][0]["number"] == k for k, r in recs.items())


def test_dates_written_year_month_day_and_other_forms_kept():
    recs, _d, notes, *_ = build()
    assert recs["KSG990001"]["dates_as_written"] == {
        "Original issue date": "2004-07-01", "Issue date": "2019-07-01", "Effective date": "2019-07-01",
        "Expiration date": "2024-06-30"}
    assert recs["TXG990005"]["dates_as_written"]["Original issue date"] == "2019"
    assert recs["TXG990005"]["dates_as_written"]["Termination date"] == "2022-10-15"
    assert notes["dates kept as written (not MM/DD/YYYY)"] == 1
    assert recs["NYG990010"]["dates_as_written"] == {}


def test_name_is_the_facilitys_address_is_the_location():
    r = build()[0]["KSG990001"]
    assert r["name_as_written"] == "Example Prairie Feedyard"
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"]) == (
        "1200 Example Road", "location", "Exampleton")
    assert r["county_as_written"] is None
    assert r["link_ids"] == {"npdes_permit": "KSG990001", "frs_id": "110099999001", "county_code": "KS999",
                             "master_general_permit": "KSG990000"}
    assert r["record_url"] is None


def with_facility(key, **cells):
    c, p, f = fixture_rows()
    for row in f:
        if row["NPDES_ID"] == key:
            row.update(cells)
    return build(c, p, f)


@pytest.mark.parametrize("cell", ["1200 Example Road, Exampleton, KS 66999",
                                  "1200 Example Road,  EXAMPLETON,  ks   66999 ",
                                  "1200 Example Road , exampleton, KS 66999"])
def test_an_address_ending_with_the_records_own_town_state_and_zip_keeps_its_street_part(cell):
    recs, _d, notes, *_ = with_facility("KSG990001", LOCATION_ADDRESS=cell, ZIP="66999")
    r = recs["KSG990001"]
    assert (r["address_as_written"], r["town_as_written"], r["address_basis"]) == (
        "1200 Example Road", "Exampleton", "location")
    assert notes[EPA.TOWN_LEFT_OUT] == 1 and "66999" not in json.dumps(r)


@pytest.mark.parametrize("cell,zip_code", [
    ("1200 Example Road, Otherton, KS 66999", "66999"),         # another town
    ("1200 Example Road, Exampleton, NE 66999", "66999"),       # another state
    ("1200 Example Road, Exampleton, KS 66998", "66999"),       # another ZIP code
    ("1200 Example Road, Exampleton, KS 66999", "66999-1234"),  # the file's ZIP code in another form
    ("1200 Example Road, Exampleton, KS 66999", ""),            # no ZIP code to compare with
    ("1200 Example Road, Exampleton", "66999"),                 # the town alone
    ("1200 Example Road Exampleton KS 66999", "66999"),         # not in the form town, state and ZIP
    ("1200 Example Road, Exampleton,KS 66999", "66999"),
    (", Exampleton, KS 66999", "66999"),                        # nothing before the ending
    ("1200 Exampleton, KS 66999 Road", "66999"),
])
def test_any_other_address_is_kept_as_written(cell, zip_code):
    recs, _d, notes, *_ = with_facility("KSG990001", LOCATION_ADDRESS=cell, ZIP=zip_code)
    assert recs["KSG990001"]["address_as_written"] == cell.rstrip()
    assert EPA.TOWN_LEFT_OUT not in notes


def test_facility_rows_that_differ_only_in_the_zip_code_agree_and_give_no_zip_to_compare():
    c, p, f = fixture_rows()
    one = next(r for r in f if r["NPDES_ID"] == "KSG990001")
    one.update(LOCATION_ADDRESS="1200 Example Road, Exampleton, KS 66999", ZIP="66999")
    f.append(dict(one, ZIP="66998"))
    recs, _d, notes, withheld, _s = build(c, p, f)
    assert "KSG990001" not in withheld and withheld == build()[3]
    assert recs["KSG990001"]["address_as_written"] == "1200 Example Road, Exampleton, KS 66999"


def test_the_whole_read_compares_the_facility_rows_zip_code():
    text = (FIX / MEMBERS[EPA.FACILITIES]).read_text().replace(
        "Example Prairie Feedyard,1200 Example Road,c/o Example Owner,Exampleton,KS999,KS,00000-0000",
        'Example Prairie Feedyard,"1200 Example Road, Exampleton, KS 00000-0000",c/o Example Owner,Exampleton,KS999,'
        'KS,00000-0000')
    members = {n: (FIX / f).read_bytes() for n, f in MEMBERS.items()}
    members[EPA.FACILITIES] = text.encode()
    res, _c = read(Host(archive(members)))
    r = next(x for x in res.records if x["source_key"] == "KSG990001")
    assert r["address_as_written"] == "1200 Example Road" and res.notes[EPA.TOWN_LEFT_OUT] == 1


def test_placeholders_are_no_address_and_no_town():
    r = build()[0]["PRG990007"]
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"]) == (None, None, None)
    for word in ("Address Unknown", "Unknown", "TBD", "N/A", "Not Available", "None", "unk", "-", "0"):
        assert EPA.place(word) is None, word
    assert EPA.place("12 Unknown Creek Road") == "12 Unknown Creek Road"


def test_mail_only_address_never_the_place():
    recs, _d, notes, *_ = build()
    for k in ("NE0990002", "VAG990012"):          # a post office box; a route box
        r = recs[k]
        assert (r["address_as_written"], r["address_basis"], r["town_as_written"]) == (None, None, None), k
        assert r["lat"] is not None and r["point_basis"] == "epa_facility"
    assert notes[EPA.ADDRESS_MAIL_ONLY] == 2
    assert notes["points beside an address that receives mail only"] == 2


def test_point_is_epas_facility_point():
    recs, _d, notes, *_ = build()
    r = recs["KSG990001"]
    assert (r["lat"], r["lon"], r["point_basis"]) == (38.12345, -98.54321, "epa_facility")
    assert r["point_words"] is None and "point_outside_box" not in r


def test_point_outside_the_state_box_kept_and_noted():
    recs, _d, notes, *_ = build()
    r = recs["OK0990004"]
    assert (r["lat"], r["lon"], r.get("point_outside_box")) == (36.8, 101.0, True)
    assert notes["points outside the state's box"] == 1


def test_no_point_from_zero_a_word_or_a_blank():
    recs, _d, notes, *_ = build()
    for k in ("NYG990010", "FLG990015", "TXG990005", "WYG990006"):
        assert (recs[k]["lat"], recs[k]["lon"], recs[k]["point_basis"]) == (None, None, "none"), k
    assert notes["points that are not a pair of numbers, or zero"] == 2
    assert notes["operations without a point"] == 5        # KS0990017, the unpermitted facility record, has no row


def test_no_facility_row_state_and_name_from_the_permit():
    recs, _d, notes, *_ = build()
    r = recs["WYG990006"]
    assert (r["state"], r["name_as_written"], r["address_as_written"]) == ("WY", "Example Sheep Lot", None)
    assert notes["permits with no facility row (state from the permit number)"] == 2       # and KS0990017


def test_state_is_where_the_facility_is():
    recs, _d, notes, *_ = build()
    assert recs["MDG990011"]["state"] == "DE"
    assert notes["facility state differs from the permit number's letters"] == 1
    assert {r["state"] for r in recs.values()} == {"KS", "NE", "CO", "OK", "TX", "WY", "PR", "NY", "DE", "VA", "FL"}


def test_contact_text_never_reaches_a_record():
    recs, _d, notes, *_ = build()
    text = json.dumps(list(recs.values()))
    for v in NEVER:
        assert v not in text, v
    assert notes[base.CONTACT_NOTE] == 2
    # the facility name that read as a telephone number is blank: the permit's own name is used
    assert recs["NYG990010"]["name_as_written"] == "Example Hills Dairy"
    assert recs["FLG990015"]["name_as_written"] is None


def test_no_animals_family_not_stated():
    for r in build()[0].values():
        assert r["animals_as_written"] == [] and r["norm"] == {"family": "not_stated", "status": r["norm"]["status"],
                                                              "class_as_listed": None}
        assert r["type_as_written"] == ("Unpermitted Facility" if EPA.unpermitted(r) else None)
        assert r["county_as_written"] is None


def test_receiving_water_as_written():
    recs = build()[0]
    assert recs["NE0990002"]["receiving_water_as_written"] == "Example River"
    assert recs["PRG990007"]["receiving_water_as_written"] == "Rio Ejemplo"
    assert recs["COG990003"]["receiving_water_as_written"] is None


def test_unknown_status_or_type_stops_the_read_on_any_version():
    c, p, f = fixture_rows()
    p2 = copy.deepcopy(p)
    next(x for x in p2 if x["EXTERNAL_PERMIT_NMBR"] == "KSG990001" and x["VERSION_NMBR"] == "1")[
        "PERMIT_STATUS_CODE"] = "XYZ"
    with pytest.raises(base.UnknownWord):
        EPA.build(c, p2, f, AT)
    p3 = copy.deepcopy(p)
    p3[0]["PERMIT_TYPE_CODE"] = "ZZZ"
    with pytest.raises(base.UnknownWord):
        EPA.build(c, p3, f, AT)


def test_a_cafo_permit_with_no_current_version_fails_the_count():
    c, p, f = fixture_rows()
    p = [x for x in p if not (x["EXTERNAL_PERMIT_NMBR"] == "NE0990002")]
    with pytest.raises(base.ReadError) as e:
        EPA.build(c, p, f, AT)
    assert e.value.kind == "count_mismatch"


def test_ids_and_records_stable_in_another_row_order():
    c, p, f = fixture_rows()
    a = build()[0]
    b = build(list(reversed(c)), list(reversed(p)), list(reversed(f)))[0]
    assert a == b


def test_repeated_identical_rows_are_one():
    c, p, f = fixture_rows()
    recs = build(c + c[:3], p + [p[0]], f + [f[0]])[0]
    assert recs == build()[0]


def test_disagreeing_facility_rows_withheld():
    c, p, f = fixture_rows()
    extra = dict(next(x for x in f if x["NPDES_ID"] == "KSG990001"), GEOCODE_LATITUDE="38.2")
    recs, dropped, _n, withheld, _s = build(f=f + [extra])
    assert "KSG990001" not in recs and withheld == ["KSG990001", "PAG990009"]
    assert dropped["permits whose rows disagree"] == 2


def test_per_state_table():
    states = build()[4]
    assert states["KS"] == {"permits": 2, "in_force": 1, "not_in_force": 0, "not_stated": 1, "with_point": 1,
                            "in_force_with_point": 1, "unpermitted": 1, "unpermitted_with_point": 0}
    assert states["OK"] == {"permits": 1, "in_force": 0, "not_in_force": 0, "not_stated": 1, "with_point": 1,
                            "in_force_with_point": 0, "unpermitted": 0, "unpermitted_with_point": 0}
    assert states["WY"] == {"permits": 1, "in_force": 1, "not_in_force": 0, "not_stated": 0, "with_point": 0,
                            "in_force_with_point": 0, "unpermitted": 0, "unpermitted_with_point": 0}
    assert sum(s["permits"] for s in states.values()) == 12


def test_the_shared_boxes_cover_every_jurisdiction():
    assert len(EPA.JURISDICTIONS) == 52 and set(EPA.JURISDICTIONS) == set(schema.STATE_BOX)
    assert "DC" in EPA.JURISDICTIONS and "PR" in EPA.JURISDICTIONS
    for st in EPA.JURISDICTIONS:
        w, s, e, n = schema.STATE_BOX[st]
        assert -180 <= w < e <= 180 and -90 <= s < n <= 90, st
    # a few places inside their boxes (invented points at known towns' latitudes)
    for st, lat, lon in (("KS", 38.5, -98.0), ("PR", 18.2, -66.5), ("HI", 21.3, -157.8), ("AK", 61.2, -149.9),
                         ("DC", 38.9, -77.03), ("WY", 42.9, -106.3), ("TX", 31.0, -100.0), ("FL", 25.8, -80.2)):
        assert schema.in_box(st, lat, lon), st


def test_records_of_other_states_need_their_boxes_in_the_shared_table(monkeypatch):
    """Without its state's box the shared check refuses a record."""
    rec = build()[0]["KSG990001"]
    monkeypatch.delitem(schema.STATE_BOX, "KS")
    with pytest.raises(schema.OperationError):
        schema.check_operation(copy.deepcopy(rec))


# ------------------------------------------------------------------ the archive by ranges

def test_read_by_ranges_whole():
    host = Host(archive())
    res, c = read(host)
    assert res.stated_count == 18 and res.rows_read == 18 and len(res.records) == 12
    assert res.source_updated == "2026-12-20T20:34:43Z"
    assert res.withheld == ["PAG990009"]
    assert c.meter.requests == 8                    # the tail, then one range per member (the two code members twice)
    assert all(h["Range"].startswith("bytes=") for h in host.calls)
    assert all(h.get("If-Match") == ETAG for h in host.calls[1:])
    assert all(h.get("Accept-Encoding") == "identity" for h in host.calls)
    recs = {r["source_key"]: r for r in base.check_records(res.records)}
    assert recs == build()[0]
    assert c.meter.bytes > 0


def test_read_in_small_ranges(monkeypatch):
    monkeypatch.setattr(EPA, "CHUNK_BYTES", 200)
    res, c = read(Host(archive()))
    assert len(res.records) == 12 and c.meter.requests > 6


def test_stored_members_read_too():
    res, _c = read(Host(archive(stored=True)))
    assert len(res.records) == 12


def test_directory_before_the_tail_takes_one_more_range(monkeypatch):
    monkeypatch.setattr(EPA, "TAIL_BYTES", 120)
    res, c = read(Host(archive(pad=4096)))
    assert len(res.records) == 12 and c.meter.requests == 9


def test_last_modified_is_the_change_probe():
    c = ctx(Host(archive()))
    p = EPA.probe(c)
    assert p["source_updated"] == "2026-12-20T20:34:43Z" and c.meter.requests == 1
    assert set(p["archive"]["members"]) == set(MEMBERS)


def test_without_etag_if_unmodified_since_is_sent():
    host = Host(archive(), etag="")
    read(host)
    assert all(h.get("If-Unmodified-Since") == MODIFIED and "If-Match" not in h for h in host.calls[1:])


def test_archive_changed_during_the_read_is_refused():
    host = Host(archive())
    c = ctx(host)
    p = EPA.probe(c)
    host.etag = '"another"'
    with pytest.raises(base.ReadError) as e:
        EPA.read(c, p)
    assert e.value.kind == "refused"


def test_a_host_that_ignores_the_range_is_refused():
    with pytest.raises(base.ReadError) as e:
        read(Host(archive(), status=200))
    assert e.value.kind == "refused"


def test_an_answer_cut_short_fails():
    host = Host(archive())
    c = ctx(host)
    p = EPA.probe(c)
    host.cut = True
    with pytest.raises(base.ReadError) as e:
        EPA.read(c, p)
    assert e.value.kind == "malformed"


def test_a_member_whose_check_sum_differs_fails():
    data = bytearray(archive(stored=True))
    body = (FIX / MEMBERS[EPA.PERMITS]).read_bytes()
    at = bytes(data).index(body)
    data[at + 10] ^= 1                                # one byte of the stored permits member changed
    with pytest.raises(base.ReadError) as e:
        read(Host(bytes(data)))
    assert e.value.kind == "malformed"


def test_a_missing_member_or_column_fails():
    members = {n: (FIX / f).read_bytes() for n, f in MEMBERS.items()}
    with pytest.raises(base.ReadError) as e:
        read(Host(archive({k: v for k, v in members.items() if k != EPA.FACILITIES})))
    assert e.value.kind == "columns"
    bad = dict(members)
    bad[EPA.FACILITIES] = bad[EPA.FACILITIES].replace(b"GEOCODE_LATITUDE", b"LATITUDE", 1)
    with pytest.raises(base.ReadError) as e:
        read(Host(archive(bad)))
    assert e.value.kind == "columns"


def test_a_row_with_another_cell_count_fails():
    members = {n: (FIX / f).read_bytes() for n, f in MEMBERS.items()}
    members[EPA.FACILITIES] += b"1,KSG990099,extra\r\n"
    with pytest.raises(base.ReadError) as e:
        read(Host(archive(members)))
    assert e.value.kind == "malformed"


def test_text_that_is_not_utf8_fails():
    members = {n: (FIX / f).read_bytes() for n, f in MEMBERS.items()}
    members[EPA.PERMITS] = members[EPA.PERMITS].replace(b"Example Dairy", b"Example D\xe9iry", 1)
    with pytest.raises(base.ReadError) as e:
        read(Host(archive(members)))
    assert e.value.kind == "malformed"


# the classes an answer can be cut with (requests' own, and urllib3's and http.client's when no requests class wraps
# them), each with the network kind operations.base gives it; none leaves the reader as anything but a ReadError
CUTS = [
    (lambda: requests.exceptions.ChunkedEncodingError("Example Road"), "connection_cut"),
    (lambda: requests.ConnectionError(__import__("urllib3").exceptions.ReadTimeoutError(None, "u", "Example")),
     "timeout"),
    (lambda: __import__("urllib3").exceptions.ProtocolError("Example", __import__("http.client").client
                                                             .IncompleteRead(b"")), "connection_cut"),
    (lambda: __import__("urllib3").exceptions.IncompleteRead(5, 10), "connection_cut"),
    (lambda: __import__("urllib3").exceptions.ReadTimeoutError(None, "u", "Example"), "timeout"),
    (lambda: __import__("http.client").client.IncompleteRead(b"Example"), "connection_cut"),
    (lambda: __import__("socket").timeout("Example"), "timeout"),
]


class CutHost(Host):
    """EPA's host whose answers break after their first bytes, with the given class, from the response's own stream."""

    def __init__(self, data, error, after=0):
        super().__init__(data)
        self.error, self.after = error, after

    def __call__(self, url, headers=None, **kw):
        r = super().__call__(url, headers, **kw)
        if len(self.calls) <= self.after:
            return r
        body, error = r._content, self.error

        def iter_content(n):
            yield body[:10]
            raise error()
        r.iter_content = iter_content
        return r


@pytest.mark.parametrize("error,kind", CUTS)
@pytest.mark.parametrize("after", [0, 1])          # the tail's answer (_body), or a member's range (member_bytes)
def test_an_answer_cut_twice_is_a_network_kind(error, kind, after):
    host = CutHost(archive(), error, after)
    c = ctx(host)
    with pytest.raises(base.ReadError) as e:
        EPA.read(c, EPA.probe(c)) if after else EPA.probe(c)
    assert e.value.kind == kind and "Example" not in str(e.value)
    assert len(host.calls) == after + 2              # the rest of the range asked once, cut again: not asked a third time
    size = len(host.data)
    first = (size - min(EPA.TAIL_BYTES, size), size - 1) if after == 0 else \
        tuple(int(x) for x in re.fullmatch(r"bytes=(\d+)-(\d+)", host.calls[-2]["Range"]).groups())
    assert host.calls[-1]["Range"] == f"bytes={first[0] + 10}-{first[1]}"     # from the first byte not yet received
    assert len(c.asked_twice) == 1


@pytest.mark.parametrize("error,kind", [*CUTS, (lambda: requests.ConnectTimeout("Example"), "no_connection")])
def test_a_request_that_fails_on_the_network_is_a_network_kind(error, kind):
    calls = []

    def host(url, **kw):
        calls.append(kw)
        raise error()
    with pytest.raises(base.ReadError) as e:
        read(host)
    assert e.value.kind == kind and "Example" not in str(e.value)
    assert len(calls) == 2                           # the tail asked once more, then the failure is the read's


# ------------------------------------------------------------------ a range asked once more

class Flaky(Host):
    """EPA's host with a plan for some requests, by number from 1: ("cut", n) gives the first n bytes of the answer and
    then a network error (error) from its stream; ("raise", exception) answers nothing; ("status", code) answers that
    status; ("from", n) answers the range from n bytes later than asked."""

    def __init__(self, data, plan, error=lambda: requests.exceptions.ChunkedEncodingError("Example Road")):
        super().__init__(data)
        self.plan, self.error = plan, error

    def __call__(self, url, headers=None, **kw):
        how, arg = self.plan.get(len(self.calls) + 1, (None, None))
        if how == "raise":
            self.calls.append(dict(headers or {}))
            raise arg()
        asked = dict(headers or {})
        if how == "from":
            a, b = re.fullmatch(r"bytes=(\d+)-(\d+)", asked["Range"]).groups()
            headers = {**asked, "Range": f"bytes={int(a) + arg}-{b}"}
        r = super().__call__(url, headers, **kw)
        self.calls[-1] = asked
        if how == "status":
            r.status_code = arg
        if how == "cut":
            body, error = r._content, self.error

            def iter_content(n):
                yield body[:arg]
                raise error()
            r.iter_content = iter_content
        return r


def flaky_read(host, cap=30):
    slept = []
    c = base.Context(source_id=EPA.SOURCE_ID, read_at=AT, meter=base.Meter(cap), get=host, sleep=slept.append)
    return EPA.read(c, EPA.probe(c)), c, slept


def uncut():
    return {r["source_key"]: r for r in base.check_records(read(Host(archive()))[0].records)}


def ranges(host):
    return [h["Range"] for h in host.calls]


@pytest.mark.parametrize("call, given", [(1, 10), (1, 100), (2, 10), (2, 300), (3, 1), (4, 500)])
def test_a_range_cut_on_the_network_is_asked_once_more_from_the_next_byte(call, given):
    """call 1 is the tail (a suffix range), 2 to 4 members' ranges (the two code members, then the first again); 10
    bytes is inside a member's local header, more is inside its packed data."""
    host = Flaky(archive(), {call: ("cut", given)})
    res, c, slept = flaky_read(host)
    assert {r["source_key"]: r for r in base.check_records(res.records)} == uncut()
    assert len(host.calls) == 9 and c.meter.requests == 9 and len(c.asked_twice) == 1
    first, again = ranges(host)[call - 1], ranges(host)[call]
    if call == 1:
        size = len(archive())
        start = size - min(EPA.TAIL_BYTES, size)
        assert first == f"bytes=-{EPA.TAIL_BYTES}" and again == f"bytes={start + given}-{size - 1}"
        assert host.calls[call].get("If-Match") == ETAG      # the rest of the tail belongs to the same archive
    else:
        a, b = re.fullmatch(r"bytes=(\d+)-(\d+)", first).groups()
        assert again == f"bytes={int(a) + given}-{b}"
    assert slept.count(base.RETRY_PAUSE_S) == 1 and base.RETRY_PAUSE_S == 20.0


def test_the_line_counts_the_range_asked_twice(tmp_path):
    host = Flaky(archive(), {3: ("cut", 300)})
    e = base.run_source(EPA, ctx(host), tmp_path / "operations")
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert e["last_run"]["requests"] == 9 and e["last_run"]["asked_twice"] == 1
    assert base.log_line(e).endswith("requests 9, bytes " + str(e["last_run"]["bytes"]) + ", requests asked twice 1")
    assert e["last_run"]["bytes"] == ctx_bytes_uncut()


def ctx_bytes_uncut():
    _res, c = read(Host(archive()))
    return c.meter.bytes


def test_each_range_is_asked_once_more_on_its_own():
    host = Flaky(archive(), {2: ("cut", 10), 4: ("cut", 300)})
    res, c, _slept = flaky_read(host)
    assert {r["source_key"]: r for r in base.check_records(res.records)} == uncut()
    assert len(host.calls) == 10 and len(c.asked_twice) == 2


def test_the_directory_before_the_tail_is_asked_once_more_too(monkeypatch):
    monkeypatch.setattr(EPA, "TAIL_BYTES", 120)
    host = Flaky(archive(pad=4096), {2: ("cut", 50)})
    res, c, _slept = flaky_read(host)
    assert len(res.records) == 12 and len(host.calls) == 10 and len(c.asked_twice) == 1
    a, b = re.fullmatch(r"bytes=(\d+)-(\d+)", ranges(host)[1]).groups()
    assert ranges(host)[2] == f"bytes={int(a) + 50}-{b}"


@pytest.mark.parametrize("plan, kind", [
    ({1: ("raise", lambda: requests.ConnectTimeout("Example"))}, "no_connection"),
    ({3: ("raise", lambda: requests.ReadTimeout("Example"))}, "timeout"),
    ({2: ("status", 503)}, "server_error"),
    ({4: ("status", 500)}, "server_error"),
    ({3: ("status", 502)}, "server_error"),
    ({3: ("status", 504)}, "server_error"),
])
def test_a_range_whose_request_failed_on_the_network_is_asked_once_more_whole(plan, kind):
    (call, _), = plan.items()
    host = Flaky(archive(), plan)
    res, c, slept = flaky_read(host)
    assert {r["source_key"]: r for r in base.check_records(res.records)} == uncut()
    assert len(host.calls) == 9 and len(c.asked_twice) == 1 and slept.count(base.RETRY_PAUSE_S) == 1
    assert ranges(host)[call - 1] == ranges(host)[call]
    # asked a second time with the same failure: that failure is the read's
    host = Flaky(archive(), {**plan, call + 1: plan[call]})
    with pytest.raises(base.ReadError) as e:
        flaky_read(host)
    assert e.value.kind == kind and len(host.calls) == call + 1


def test_a_range_asked_again_after_its_request_failed_is_not_asked_a_third_time_when_cut():
    host = Flaky(archive(), {2: ("status", 503), 3: ("cut", 10)})
    with pytest.raises(base.ReadError) as e:
        flaky_read(host)
    assert e.value.kind == "connection_cut" and len(host.calls) == 3


@pytest.mark.parametrize("shift", [1, -1])
def test_the_rest_of_a_range_from_another_byte_fails_the_read(shift):
    host = Flaky(archive(), {3: ("cut", 300), 4: ("from", shift)})
    with pytest.raises(base.ReadError) as e:
        flaky_read(host)
    assert e.value.kind == "malformed" and len(host.calls) == 4


def test_the_rest_of_a_range_that_is_not_a_206_fails_the_read():
    host = Flaky(archive(), {3: ("cut", 300), 4: ("status", 200)})
    with pytest.raises(base.ReadError) as e:
        flaky_read(host)
    assert e.value.kind == "refused" and len(host.calls) == 4


def test_the_rest_of_a_range_cut_short_without_a_network_error_fails_the_read():
    class Short(Flaky):
        def __call__(self, url, headers=None, **kw):
            r = super().__call__(url, headers, **kw)
            if len(self.calls) == 4:
                r._content = r._content[:5]          # the rest's answer ends early, with no network error
            return r
    host = Short(archive(), {3: ("cut", 40)})
    with pytest.raises(base.ReadError) as e:
        flaky_read(host)
    assert e.value.kind == "malformed" and len(host.calls) == 4


@pytest.mark.parametrize("cap, call", [(2, 2), (4, 4), (1, 1)])
def test_no_second_request_when_the_budget_is_spent(cap, call):
    host = Flaky(archive(), {call: ("cut", 10)})
    with pytest.raises(base.ReadError) as e:
        flaky_read(host, cap=cap)
    assert e.value.kind == "connection_cut" and len(host.calls) == call


def test_no_second_request_after_a_request_failure_when_the_budget_is_spent():
    host = Flaky(archive(), {2: ("status", 503)})
    slept = []
    c = base.Context(source_id=EPA.SOURCE_ID, read_at=AT, meter=base.Meter(2), get=host, sleep=slept.append)
    with pytest.raises(base.ReadError) as e:
        EPA.read(c, EPA.probe(c))
    assert e.value.kind == "server_error" and len(host.calls) == 2 and not c.asked_twice
    assert base.RETRY_PAUSE_S not in slept


@pytest.mark.parametrize("call", [1, 3])          # the tail, a member's range
def test_the_rest_of_a_range_is_never_asked_without_a_condition_on_the_archive(call):
    host = Flaky(archive(), {call: ("cut", 10)})
    host.etag, host.modified = 'W/"5596c5e0"', ""     # a weak ETag only: neither If-Match nor If-Unmodified-Since
    with pytest.raises(base.ReadError) as e:
        flaky_read(host)
    assert e.value.kind == "connection_cut" and len(host.calls) == call
    host = Flaky(archive(), {call: ("cut", 10)})
    host.etag = 'W/"5596c5e0"'                        # with a Last-Modified date: the rest is asked on that condition
    res, c, _slept = flaky_read(host)
    assert len(res.records) == 12 and len(c.asked_twice) == 1
    assert host.calls[call].get("If-Unmodified-Since") == MODIFIED and "If-Match" not in host.calls[call]


def test_a_whole_range_received_then_cut_has_nothing_left_to_ask():
    host = Flaky(archive(), {2: ("cut", 10 ** 9)})
    with pytest.raises(base.ReadError) as e:
        flaky_read(host)
    assert e.value.kind == "connection_cut" and len(host.calls) == 2


@pytest.mark.parametrize("plan, kind", [
    ({3: ("status", 403)}, "refused"), ({3: ("status", 404)}, "refused"), ({3: ("status", 429)}, "refused"),
    ({3: ("status", 412)}, "refused"), ({3: ("status", 200)}, "refused"),
    ({3: ("raise", lambda: __import__("http_fallback").BotCheck("Example"))}, "bot_check"),
    ({3: ("raise", lambda: requests.exceptions.SSLError("Example"))}, "request"),
    ({3: ("raise", lambda: KeyError("Example"))}, "transport"),
    ({3: ("from", 1)}, "malformed"),
])
def test_other_failures_of_a_range_are_never_asked_again(plan, kind):
    host = Flaky(archive(), plan)
    with pytest.raises(base.ReadError) as e:
        flaky_read(host)
    assert e.value.kind == kind and len(host.calls) == 3


def test_a_long_or_short_answer_or_a_failure_of_content_is_never_asked_again():
    host = Host(archive())
    c = ctx(host)
    p = EPA.probe(c)
    host.cut = True                                  # short, with no network error
    with pytest.raises(base.ReadError) as e:
        EPA.read(c, p)
    # the failing range is asked once (the code members' second read asks their ranges again by design)
    assert e.value.kind == "malformed" and not c.asked_twice and ranges(host).count(ranges(host)[-1]) == 1

    class Long(Host):
        def __call__(self, url, headers=None, **kw):
            r = super().__call__(url, headers, **kw)
            if len(self.calls) == 2:
                r._content += b"x"
            return r
    host = Long(archive())
    with pytest.raises(base.ReadError) as e:
        read(host)
    assert e.value.kind == "malformed" and len(host.calls) == 2
    data = bytearray(archive(stored=True))
    at = bytes(data).index((FIX / MEMBERS[EPA.PERMITS]).read_bytes())
    data[at + 10] ^= 1
    host = Host(bytes(data))
    with pytest.raises(base.ReadError) as e:
        read(host)
    assert e.value.kind == "malformed" and len(host.calls) == 7      # the tail and six member reads: none asked again


def test_the_transports_own_fault_is_its_fixed_kind():
    def host(url, **kw):
        raise KeyError("Example Road")
    with pytest.raises(base.ReadError) as e:
        read(host)
    assert e.value.kind == "transport" and "Example" not in str(e.value)
    assert re.fullmatch(r"KeyError at test_operations_epa\.py:\d+", e.value.raised)


def test_request_budget_is_kept():
    with pytest.raises(base.ReadError) as e:
        read(Host(archive()), cap=2)
    assert e.value.kind == "budget"


# ------------------------------------------------------------------ the farm permit set through the whole read

# invented rows the CAFO component alone never brings in: a livestock-coded individual permit, a coverage under a
# general permit for feeding operations (the component on the master, an animal name), and one permit left out by each
# rule of operations.farm_permits that the whole read can show
SET_PERMITS = (
    b"9900201,IA0990201,0,NON-POTW,NPD,N,EFF,,,EX0001,Example Run,Example Ridge Hogs,ST6,03/01/2019,03/01/2024,"
    b"Example State Agency,04/01/2024,03/31/2029,,,,,,,,,,999999999999 - Example Creek\r\n"
    b"9900202,COG990202,0,NON-POTW,GPC,N,EFF,,,EX0001,,Example Mesa Dairy,ST6,06/01/2022,06/01/2022,"
    b"Example State Agency,06/01/2022,05/31/2027,,,,,,COG990299,,,,999999999999 - Example Creek\r\n"
    b"9900203,COG990299,0,NON-POTW,NGP,N,EFF,,,EX0001,,Example Animal Feeding General Permit,ST6,01/01/2022,"
    b"01/01/2022,Example State Agency,01/01/2022,12/31/2031,,,,,,,,,,999999999999 - Example Creek\r\n"
    b"9900204,PAD990203,0,NON-POTW,NPD,N,EFF,,,EX0001,,Example Proposed Barn,ST6,01/01/2025,01/01/2025,"
    b"Example State Agency,01/01/2025,12/31/2029,,,,,,,,,,999999999999 - Example Creek\r\n"
    b"9900205,MSG990204,0,NON-POTW,GPC,N,TRM,,,EX0001,,Example Broiler Site,ST6,01/01/2020,01/01/2020,"
    b"Example State Agency,01/01/2020,12/31/2024,,03/03/2021,,,,MSR990000,,,,999999999999 - Example Creek\r\n"
    b"9900206,MSR990000,0,NON-POTW,NGP,N,EFF,,,EX0001,,Example Construction General Permit,ST6,01/01/2020,"
    b"01/01/2020,Example State Agency,01/01/2020,12/31/2029,,,,,,,,,,999999999999 - Example Creek\r\n"
    b"9900207,NJ0990205,0,POTW,NPD,N,ADC,,,EX0001,,Example Township Sewer Plant,ST6,01/01/2010,01/01/2015,"
    b"Example State Agency,01/01/2015,12/31/2019,,,,,,,,,,999999999999 - Example Creek\r\n"
    b"9900208,NV0990206,0,NON-POTW,NPD,N,EFF,,,EX0001,,Example Trout Hatchery,ST6,01/01/2018,01/01/2023,"
    b"Example State Agency,01/01/2023,12/31/2027,,,,,,,,,,999999999999 - Example Creek\r\n"
    b"9900209,TX0990207,0,NON-POTW,NPD,N,TRM,,,EX0001,,Example Packing Plant,ST6,01/01/2001,01/01/2006,"
    b"Example State Agency,01/01/2006,12/31/2010,,05/05/2009,,,,,,,,999999999999 - Example Creek\r\n"
    b"9900210,GA0990208,0,NON-POTW,NPD,N,TRM,,,EX0001,,Example Creek Hogs,ST6,01/01/2001,01/01/2006,"
    b"Example State Agency,01/01/2006,12/31/2010,,05/05/2009,,,,,,,,999999999999 - Example Creek\r\n")
SET_FACILITIES = (
    b"8800201,IA0990201,110099999201,POF,Example Ridge Hogs,40 Example Lane,,Exampleburg,IA999,IA,00000-0000,"
    b"42.1,-93.5,Example class\r\n"
    b"8800202,COG990202,110099999202,POF,Example Mesa Dairy,50 Example Lane,,Exampleford,CO999,CO,00000-0000,"
    b"40.2,-104.6,Example class\r\n"
    b"8800203,GA0990208,110099999203,POF,Example Creek Hogs,60 Example Lane,,Examplehill,GA999,GA,00000-0000,"
    b"32.1,-83.2,Example class\r\n")
SET_SICS = (b'"IA0990201","0213","Hogs","Y"\r\n"MSG990204","0251","Broiler, Fryer, And Roaster Chickens","Y"\r\n'
            b'"NJ0990205","0241","Dairy Farms","Y"\r\n"NV0990206","0921","Fish Hatcheries And Preserves","Y"\r\n'
            b'"TX0990207","0211","Beef Cattle Feedlots","N"\r\n"TX0990207","2011","Meat Packing Plants","Y"\r\n'
            b'"GA0990208","0213","Hogs","N"\r\n')
SET_NAICS = (b'"PAD990203","112320","Broilers and Other Meat Type Chicken Production","Y"\r\n'
             b'"NV0990206","112990","All Other Animal Production","Y"\r\n')


def set_members():
    members = {n: (FIX / f).read_bytes() for n, f in MEMBERS.items()}
    members[EPA.PERMITS] += SET_PERMITS
    members[EPA.FACILITIES] = members[EPA.FACILITIES].rstrip(b"\r\n") + b"\r\n" + SET_FACILITIES
    members["NPDES_SICS.csv"] = members["NPDES_SICS.csv"].replace(b"\r\n", b"\n").rstrip(b"\n") + b"\n" + \
        SET_SICS.replace(b"\r\n", b"\n")
    members["NPDES_NAICS.csv"] = members["NPDES_NAICS.csv"].replace(b"\r\n", b"\n").rstrip(b"\n") + b"\n" + \
        SET_NAICS.replace(b"\r\n", b"\n")
    members[EPA.COMPONENTS] = members[EPA.COMPONENTS].rstrip(b"\r\n") + b'\r\n"COG990299","CAF","CAFO"\r\n'
    return members


def test_the_farm_permit_set_through_the_whole_read():
    res, c = read(Host(archive(set_members())))
    recs = {r["source_key"]: r for r in base.check_records(res.records)}
    # GA0990208: its one livestock code is not flagged primary and the file names no primary code for it
    assert set(recs) - set(build()[0]) == {"IA0990201", "COG990202", "GA0990208"}
    assert recs["IA0990201"]["permits"][0]["kind_as_written"] == "NPDES Individual Permit"
    assert recs["COG990202"]["link_ids"]["master_general_permit"] == "COG990299"
    assert res.notes["operations by a livestock industry code (no CAFO component)"] == 2
    assert res.notes["operations by a general permit for feeding operations (no CAFO component)"] == 1
    assert res.dropped["permits of a construction stormwater series (livestock code only)"] == 1
    assert res.dropped["coverages under a general permit not for feeding operations (livestock code only)"] == 1
    assert res.dropped["public sewage plants (livestock code only)"] == 1
    assert res.dropped["fish and other aquatic animal operations (livestock code only)"] == 1
    # TX0990207: a meat packing code is its primary code (the code members' second read)
    assert res.dropped["permits whose primary industry code is not a livestock code (livestock code only)"] == 1
    assert res.dropped["master general permits (not an operation)"] == 3     # the fixtures' two and COG990299
    # 18 numbers of the fixtures, the three read, COG990299 and the five left out by a rule; the rows read are the CAF
    # and coded numbers (COG990202 comes in by its master alone)
    assert res.stated_count == 27 == len(res.records) + sum(res.dropped.values()) and res.rows_read == 26
    assert c.meter.requests == 8
    # the sewage plant flag and the industry codes decide; none reaches a record
    assert all("POTW" not in str(r) and "0213" not in str(r) for r in res.records)


def test_a_number_the_set_does_not_decide_fails_the_count(monkeypatch):
    from operations import farm_permits as FP
    real = FP.Selection.decide

    def losing(self, permits):
        out = real(self, permits)
        out.pop("IA0990201", None)
        return out
    monkeypatch.setattr(FP.Selection, "decide", losing)
    with pytest.raises(base.ReadError) as e:
        read(Host(archive(set_members())))
    assert e.value.kind == "count_mismatch"


def test_another_reader_gets_the_same_set_from_the_shared_function():
    from operations import farm_permits as FP
    host = Host(archive(set_members()))
    c = ctx(host)
    got = FP.read_farm_permits(c, EPA.archive_info(c))
    listed = {k for k, (cls, _w) in got.items() if cls == FP.NPDES}
    res, _c = read(Host(archive(set_members())))
    assert listed == {r["source_key"] for r in res.records if not EPA.unpermitted(r)} | {"PAG990009", "GUG990008"}
    assert {k for k, (cls, _w) in got.items() if cls == FP.UNPERMITTED} == {
        r["source_key"] for r in res.records if EPA.unpermitted(r)} == {"KS0990017"}
    assert got["KS0990017"] == ("unpermitted", "permits whose type is not an NPDES permit: Unpermitted Facility")
    assert got["SD0990016"][0] == "state" and got["PAD990203"] == ("out", FP.CONSTRUCTION)
    assert c.meter.requests == 7            # the tail, the two code members twice, the components, the permit file


def test_no_cafo_permit_is_empty():
    members = {n: (FIX / f).read_bytes() for n, f in MEMBERS.items()}
    members[EPA.COMPONENTS] = b'"EXTERNAL_PERMIT_NMBR","COMPONENT_TYPE_CODE","COMPONENT_TYPE_DESC"\r\n' \
                              b'"KSR990013","SWC","Stormwater Construction"\r\n'
    with pytest.raises(base.ReadError) as e:
        read(Host(archive(members)))
    assert e.value.kind == "empty"


# ------------------------------------------------------------------ through the shared run

def test_run_source_saves_then_finds_the_archive_unchanged(tmp_path):
    host = Host(archive())
    e = base.run_source(EPA, ctx(host), tmp_path / "operations")
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted" and e["saved"] is True
    assert e["last_good"]["count"] == 12 and e["last_good"]["stated_count"] == 18
    line = base.log_line(e)
    assert "us-epa-icis-cafo: accepted" in line and "Example" not in line
    assert "operations without a federal discharge permit (EPA's unpermitted facility records) 1" in line
    assert "Unpermitted Facility" not in line
    doc = json.loads((tmp_path / "operations" / "us-epa-icis-cafo.json").read_text())
    assert doc["count"] == 12
    again = base.run_source(EPA, base.Context(source_id=EPA.SOURCE_ID, read_at="2026-12-29T07:41:00Z",
                                              meter=base.Meter(), get=host, sleep=lambda s: None),
                            tmp_path / "operations")
    assert again["last_run"]["outcome"] == "unchanged" and again["last_run"]["requests"] == 1


def test_run_source_without_the_boxes_fails_the_record_check(tmp_path, monkeypatch):
    monkeypatch.delitem(schema.STATE_BOX, "KS")
    e = base.run_source(EPA, ctx(Host(archive())), tmp_path / "operations")
    assert e["failure"]["kind"] == "record_check"


def test_module_constants():
    assert EPA.SOURCE_ID == "us-epa-icis-cafo" and schema.SOURCE_ID.fullmatch(EPA.SOURCE_ID)
    assert EPA.ZIP_URL == "https://echo.epa.gov/files/echodownloads/npdes_downloads.zip"
    assert EPA.CHUNK_BYTES <= base.MAX_BYTES
    assert set(EPA.STATUS) == {"EFF", "ADC", "EXP", "NON", "PND", "RET", "TRM", ""}
    assert set(EPA.TYPE) == {"NPD", "NGP", "GPC", "SNN", "IIU", "SIN", "APR", "UFT"}


def test_fixtures_are_invented():
    text = "".join((FIX / f).read_text() for f in MEMBERS.values())
    assert re.findall(r"\b[A-Z]{2}[A-Z0-9]{7}\b", text) and all(
        k[3:5] == "99" for k in re.findall(r"\b[A-Z]{2}[A-Z0-9]{7}\b", text))
    for name in re.findall(r"(?m)^[^,]*,[A-Z]{2}[A-Z0-9]{7},[^,]*,[^,]*,([^,]*)", (FIX / MEMBERS[EPA.FACILITIES]).read_text()):
        assert name == "" or name.startswith("Example"), name


def test_source_file():
    import yaml
    reg = yaml.safe_load((Path(__file__).resolve().parents[2] / "data/sources/us-epa-icis-cafo.yaml").read_text())
    assert reg["id"] == EPA.SOURCE_ID and reg["url"] == EPA.ZIP_URL and reg["homepage"] == EPA.DICTIONARY
    assert reg["role"] == "permits" and reg["level"] == "federal" and reg["cadence"] == "weekly"
    assert set(reg["states"]) <= set(EPA.JURISDICTIONS) and "lists_only_current" not in reg
    assert reg["listed_as"] == "animal feeding operation"
    assert not re.search(r"\b(safe|safer|we|our)\b", reg["description"], re.IGNORECASE)


# ------------------------------------------------------------------ points for other lists' permit numbers (POINTS)

MS_ASKED = frozenset({"MSG990101", "MSG990102", "MSG990103", "MSG990104", "MSG990105", "MSG990106", "MSG990107"})


def read_asked(host, asked):
    c = ctx(host)
    c.asked = asked
    return EPA.read(c, EPA.probe(c)), c


def test_points_for_the_numbers_asked_by_the_current_version_and_agreeing_rows():
    res, _c = read_asked(Host(archive()), MS_ASKED)
    assert res.points == {
        "MSG990101": [32.50001, -89.70002],
        "MSG990102": None,                       # no point in the facility row
        "MSG990103": None,                       # no current version (only VERSION_NMBR 1)
        "MSG990104": None,                       # two facility rows that disagree on the point
        "MSG990105": None,                       # 0 and 0 is no point
        "MSG990106": [36.5, -87.0],              # kept as EPA gives it; the export checks the state's box
        "MSG990107": None,                       # not in the file
    }
    assert res.notes[EPA.ASKED_NOTE] == 7 and res.notes[EPA.ANSWERED_NOTE] == 2
    # the reader's own records are those of a read that was asked nothing
    assert {r["source_key"]: r for r in base.check_records(res.records)} == build()[0]


def test_nothing_but_the_number_its_version_and_the_point_is_kept_of_the_rows_asked(monkeypatch):
    seen = {}
    real = EPA.epa_points
    monkeypatch.setattr(EPA, "epa_points", lambda a, p, f: seen.update(p=p, f=f) or real(a, p, f))
    res, _c = read_asked(Host(archive()), MS_ASKED)
    assert seen["p"] and all(set(r) == {"EXTERNAL_PERMIT_NMBR", "VERSION_NMBR"} for r in seen["p"])
    assert seen["f"] and all(set(r) == {"NPDES_ID", "GEOCODE_LATITUDE", "GEOCODE_LONGITUDE"} for r in seen["f"])
    text = json.dumps(res.points)
    for word in ("Example", "Road", "Exampleville", "MS999", "EFF", "GPC"):
        assert word not in text
    assert not any(r["source_key"].startswith("MSG") for r in res.records)


def test_a_read_asked_nothing_keeps_no_points():
    res, _c = read(Host(archive()))
    assert res.points is None and EPA.ASKED_NOTE not in res.notes
    res, _c = read_asked(Host(archive()), frozenset())
    assert res.points == {} and res.notes[EPA.ASKED_NOTE] == 0 and res.notes[EPA.ANSWERED_NOTE] == 0


def ms_record(key, numbers):
    from operations import ms_mdeq_afo as MS
    rows = [{"AI ID": key, "Agency Interest Name": "Example Hen House", "Permit #": n,
             "Permit Type": "General Permit - Poultry AFO", "City": "Exampleville", "County": "Example"}
            for n in numbers]
    return MS.record(rows, AT)


def test_the_numbers_asked_are_those_of_the_asking_lists_saved_reads():
    # the registered readers' source files that say points_from_epa: true (Pennsylvania's records take the
    # department's own point, so its file does not ask)
    assert EPA.asking_sources() == ["ms-mdeq-afo", "wi-dnr-cafo"]
    ms_doc = {"operations": [ms_record("1001", ["MSG990101"]), ms_record("1002", ["MSG990104", "MSG990105"]),
                             ms_record("1003", ["NOT A NUMBER"])]}
    other = {"operations": [{"link_ids": {"npdes_permit": "KYG990001"}}]}
    docs = {"ms-mdeq-afo.json": ms_doc, "ky-eec-kndop.json": other, "ms-mdeq-afo.held.json": {
        "operations": [ms_record("1004", ["MSG990106"])]}}
    assert EPA.asked_permits(docs, ["ms-mdeq-afo"]) == {"MSG990101", "MSG990104", "MSG990105"}
    assert EPA.asked_permits({}, ["ms-mdeq-afo"]) == frozenset()          # no saved read yet: nothing asked
    assert EPA.permit_numbers({"link_ids": {"npdes_permit": ["MSG990101", "MSG990101", "x"]}}) == ["MSG990101"]


def test_the_lists_that_ask_run_before_the_reader_that_answers(monkeypatch, tmp_path):
    import importlib
    import yaml
    mods = {importlib.import_module(f"operations.{n}").SOURCE_ID: i for i, n in enumerate(base.READERS)}
    # every source file that says points_from_epa: true, not one list alone: each one whose reader is registered
    # comes before EPA's reader and is asked; no source file that asks belongs to a reader that is not registered
    # (Pennsylvania's takes the department's own point and does not ask)
    sources = Path(__file__).resolve().parents[2] / "data" / "sources"
    flagged = sorted(r["id"] for p in sources.glob("*.yaml")
                     if isinstance(r := yaml.safe_load(p.read_text()), dict) and r.get("points_from_epa") is True)
    registered = [s for s in flagged if s in mods]
    assert registered == EPA.asking_sources() == ["ms-mdeq-afo", "wi-dnr-cafo"]
    assert all(mods[s] < mods[EPA.SOURCE_ID] for s in registered)
    assert sorted(set(flagged) - set(mods)) == []
    order = []

    def fake(mod, c, state_dir):
        order.append(mod.SOURCE_ID)
        return {"source_id": mod.SOURCE_ID, "failure": None, "last_run": {"outcome": "unchanged", "requests": 0,
                                                                          "bytes": 0}}
    monkeypatch.setattr(base, "run_source", fake)
    monkeypatch.setattr(base, "run_records", fake)               # the record readers before the lists, never read here
    monkeypatch.setattr(base, "records_log_line", lambda e: e["source_id"])
    assert base.run(None, tmp_path / "operations") == 0
    # the record readers first (minutes at most, so the lists' time never keeps them from starting), then every reader
    # GitHub's runner reads, in READERS order (a reader read on the Mac's runner is skipped there)
    records = [base.load(n).SOURCE_ID for n in base.RECORD_READERS]
    lists_order = [s for s in sorted(mods, key=mods.get) if s not in base.mac_source_ids()]
    assert order[:len(records)] == records
    assert order[len(records):] == lists_order
    wf = (Path(__file__).resolve().parents[2] / ".github/workflows/operations.yml").read_text()
    assert 'operations.base run --source "$OPS_SOURCE"' in wf     # one run of every reader, in that order


def ms_generation(state, numbers=("MSG990101",)):
    """A whole generation holding a saved read of Mississippi's list with one record a number."""
    recs = base.check_records([ms_record(str(1001 + i), [n]) for i, n in enumerate(numbers)])
    doc = {"source_id": "ms-mdeq-afo", "read_at": AT, "count": len(recs), "stated_count": len(recs),
           "rows_read": len(recs), "source_updated": None, "version": 2, "dropped": {}, "notes": {},
           "operations": recs}
    try:
        index, docs = base.load_generation(state)
    except base.StateError:
        index, docs = {}, {}
    docs["ms-mdeq-afo.json"] = doc
    index["ms-mdeq-afo"] = {"source_id": "ms-mdeq-afo", "state": "MS", "read_at": AT, "probed_at": None,
                            "last_good": {k: doc[k] for k in base.SUMMARY_KEYS}, "held": None, "failure": None,
                            "last_run": {"at": AT, "outcome": "accepted"}}
    base.commit_generation(state, index, docs)


def later(host, at):
    return base.Context(source_id=EPA.SOURCE_ID, read_at=at, meter=base.Meter(), get=host, sleep=lambda s: None)


def test_run_source_saves_the_points_beside_the_read_and_reads_whole_when_the_numbers_asked_change(tmp_path):
    state = tmp_path / "operations"
    ms_generation(state)
    host = Host(archive())
    e = base.run_source(EPA, ctx(host), state)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    pts = json.loads((state / "us-epa-icis-cafo.points.json").read_text())
    assert pts == {"source_id": EPA.SOURCE_ID, "read_at": AT, "source_updated": "2026-12-20T20:34:43Z",
                   "version": EPA.VERSION, "points": {"MSG990101": [32.50001, -89.70002]}}
    line = base.log_line(e)
    assert f"{EPA.ASKED_NOTE} 1" in line and f"{EPA.ANSWERED_NOTE} 1" in line and "MSG990101" not in line
    # the saved read of the asking list is unchanged: it keeps no point
    assert json.loads((state / "ms-mdeq-afo.json").read_text())["operations"][0]["lat"] is None
    # the same numbers asked and the archive unchanged: not read again, the points kept
    again = base.run_source(EPA, later(host, "2026-12-29T07:41:00Z"), state)
    assert again["last_run"]["outcome"] == "unchanged" and again["last_run"]["requests"] == 1
    assert json.loads((state / "us-epa-icis-cafo.points.json").read_text()) == pts
    # the asking list now holds another number: the archive unchanged, yet read whole
    ms_generation(state, ("MSG990101", "MSG990106"))
    third = base.run_source(EPA, later(host, "2026-12-30T07:41:00Z"), state)
    assert third["last_run"]["outcome"] == "accepted" and third["last_run"]["requests"] > 1
    assert json.loads((state / "us-epa-icis-cafo.points.json").read_text())["points"] == {
        "MSG990101": [32.50001, -89.70002], "MSG990106": [36.5, -87.0]}


def test_a_failed_read_keeps_the_saved_points_file(tmp_path):
    state = tmp_path / "operations"
    ms_generation(state)
    base.run_source(EPA, ctx(Host(archive())), state)
    before = (state / "us-epa-icis-cafo.points.json").read_bytes()
    ms_generation(state, ("MSG990101", "MSG990106"))
    e = base.run_source(EPA, later(Host(archive(), status=500), "2026-12-29T07:41:00Z"), state)
    assert e["failure"] is not None and (state / "us-epa-icis-cafo.points.json").read_bytes() == before


GOOD_POINTS = {"source_id": EPA.SOURCE_ID, "read_at": AT, "source_updated": None, "version": 3,
               "points": {"MSG990101": [32.5, -89.7], "MSG990102": None}}


@pytest.mark.parametrize("change", [
    lambda d: d.update(extra=1), lambda d: d.pop("version"), lambda d: d.update(version=True),
    lambda d: d.update(source_id="ms-mdeq-afo"), lambda d: d.update(read_at=None), lambda d: d.update(points=[]),
    lambda d: d["points"].update({"msg990103": None}), lambda d: d["points"].update(MSG990103=[1.0]),
    lambda d: d["points"].update(MSG990103=[True, 1.0]), lambda d: d["points"].update(MSG990103=[91.0, 1.0]),
    lambda d: d["points"].update(MSG990103=[1.0, "2"]), lambda d: d["points"].update(MSG990103={"lat": 1}),
    lambda d: d["points"].update(MSG990103=[float("nan"), 1.0]),
])
def test_the_points_file_shape_check(change):
    assert base.points_doc_ok(copy.deepcopy(GOOD_POINTS), EPA.SOURCE_ID)
    bad = copy.deepcopy(GOOD_POINTS)
    change(bad)
    assert not base.points_doc_ok(bad, EPA.SOURCE_ID)


def test_a_points_file_not_in_its_shape_makes_the_state_unreadable_and_a_whole_one_is_packed(tmp_path):
    root = tmp_path / "root"
    state = root / "data/build/operations"
    ms_generation(state)
    base.run_source(EPA, ctx(Host(archive())), state)
    assert base.STATE_MEMBER.fullmatch("data/build/operations/us-epa-icis-cafo.points.json")
    archive_file = tmp_path / "ops.tar.gz"
    assert base.pack(archive_file, root) == 0
    other = tmp_path / "other"
    assert base.restore(archive_file, other) == 0
    assert (other / "data/build/operations/us-epa-icis-cafo.points.json").read_bytes() == (
        state / "us-epa-icis-cafo.points.json").read_bytes()
    bad = dict(GOOD_POINTS, points={"MSG990101": [32.5]})
    (state / "us-epa-icis-cafo.points.json").write_text(json.dumps(bad))
    with pytest.raises(base.StateError):
        base.load_generation(state)
    # a points file of a source the index does not hold is refused too
    (state / "us-epa-icis-cafo.points.json").write_text(json.dumps(GOOD_POINTS))
    (state / "ia-dnr-afo.points.json").write_text(json.dumps(dict(GOOD_POINTS, source_id="ia-dnr-afo")))
    with pytest.raises(base.StateError):
        base.load_generation(state)


@pytest.mark.parametrize("how", ["other_read_at", "other_version", "no_accepted_read"])
def test_a_points_file_that_belongs_to_no_accepted_read_makes_the_state_unreadable(tmp_path, how):
    root = tmp_path / "root"
    state = root / "data/build/operations"
    ms_generation(state)
    base.run_source(EPA, ctx(Host(archive())), state)
    index, docs = base.load_generation(state)
    pts = docs["us-epa-icis-cafo.points.json"]
    assert base.points_belong(pts, docs["us-epa-icis-cafo.json"])
    if how == "other_read_at":
        pts["read_at"] = "2026-12-15T07:41:00Z"
    elif how == "other_version":
        pts["version"] = EPA.VERSION + 1
    else:                                       # EPA's read failed and no accepted read is kept
        del docs["us-epa-icis-cafo.json"]
        index[EPA.SOURCE_ID].update(last_good=None, last_run={"at": AT, "outcome": "failed"})
    with pytest.raises(base.StateError):
        base.validate_generation(copy.deepcopy(index), copy.deepcopy(docs))
    # an archive holding such a generation is never restored
    (state / "us-epa-icis-cafo.points.json").write_text(json.dumps(pts))
    (state / "index.json").write_text(json.dumps(index))
    if how == "no_accepted_read":
        (state / "us-epa-icis-cafo.json").unlink()
    with pytest.raises(base.StateError):
        base.load_generation(state)
    assert base.pack(tmp_path / "ops.tar.gz", root) == 1


def test_an_archive_without_a_points_file_restores_and_validates(tmp_path):
    root = tmp_path / "root"
    state = root / "data/build/operations"
    ms_generation(state)
    base.run_source(EPA, ctx(Host(archive())), state)
    (state / "us-epa-icis-cafo.points.json").unlink()     # an archive written before the points file
    assert base.pack(tmp_path / "ops.tar.gz", root) == 0
    other = tmp_path / "other"
    assert base.restore(tmp_path / "ops.tar.gz", other) == 0
    index, docs = base.load_generation(other / "data/build/operations")
    assert "us-epa-icis-cafo.points.json" not in docs and index[EPA.SOURCE_ID]["last_good"]


def test_an_accepted_read_that_writes_no_points_removes_the_old_points_file(tmp_path, monkeypatch):
    state = tmp_path / "operations"
    ms_generation(state)
    base.run_source(EPA, ctx(Host(archive())), state)
    assert (state / "us-epa-icis-cafo.points.json").is_file()
    monkeypatch.setattr(EPA, "asked_permits", lambda docs: None)          # nothing asked: no points kept
    e = base.run_source(EPA, later(Host(archive()), "2027-02-01T07:41:00Z"), state)    # read whole by its age
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert not (state / "us-epa-icis-cafo.points.json").exists()
    base.load_generation(state)


def test_a_read_set_aside_takes_its_points_file_with_it(tmp_path):
    state = tmp_path / "operations"
    ms_generation(state)
    base.run_source(EPA, ctx(Host(archive())), state)
    doc = json.loads((state / "us-epa-icis-cafo.json").read_text())
    doc["operations"][0]["name_as_written"] = "Example Farm owner@example.org"   # kept under an older check
    (state / "us-epa-icis-cafo.json").write_text(json.dumps(doc))
    aside = {}
    index, docs = base.load_generation(state, aside)
    assert aside == {EPA.SOURCE_ID: doc["count"]} and "us-epa-icis-cafo.points.json" not in docs
    base.commit_generation(state, index, docs)
    base.load_generation(state)


def test_the_source_file_says_the_second_use():
    import yaml
    text = (Path(__file__).resolve().parents[2] / "data/sources/us-epa-icis-cafo.yaml").read_text()
    assert "points_from_epa: true" in text and "us-epa-icis-cafo.points.json" in text
    assert "points_from_epa" not in yaml.safe_load(text)                 # EPA's own file asks for nothing
