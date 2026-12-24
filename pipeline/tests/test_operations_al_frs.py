"""The reader of Alabama's feeding operation registrations in EPA's Facility Registry Service state file
(operations/us_epa_frs_al_cafo.py), on invented rows in the members' own columns and value forms, packed here into a
ZIP archive and served the way EPA's host answers. Every name, number, place and coordinate is invented, and every
contact value a dummy. Expected mappings are written out here, never read from the reader's own tables.

Run from pipeline/: python -m pytest tests/test_operations_al_frs.py -q
"""
from __future__ import annotations

import copy
import csv
import io
import struct
import zipfile
from pathlib import Path

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from operations import base, us_epa_frs_al_cafo as AL
from operations.schema import KEYS, check_operation

ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-24T07:41:00Z"
MODIFIED = "Tue, 08 Dec 2026 14:28:47 GMT"
CAFO = "CONCENTRATED ANIMAL FEEDING OPERATION"
ENTRANCE, CENTER = "ENTRANCE POINT OF A FACILITY OR STATION", "CENTER OF A FACILITY OR STATION"
HOUSE = "ADDRESS MATCHING-HOUSE NUMBER"
# contact values the archive carries in members and columns the reader never reads
NEVER = ("Example Contact", "555-555-0102", "example.contact@example.org", "100 MAIL ROAD", "Example Owner LLC",
         "Example Alternate Name", "Example supplemental note", "Example location description")

INTEREST_HEAD = ["REGISTRY_ID", "PGM_SYS_ACRNM", "PGM_SYS_ID", "INTEREST_TYPE", "FED_STATE_CODE", "START_DATE",
                 "START_DATE_QUALIFIER", "END_DATE", "END_DATE_QUALIFIER", "SOURCE_OF_DATA", "LAST_REPORTED_DATE",
                 "CREATE_DATE", "UPDATE_DATE", "ACTIVE_STATUS"]
PROGRAM_HEAD = ["PGM_SYS_ACRNM", "PGM_SYS_ID", "REGISTRY_ID", "PRIMARY_NAME", "LOCATION_ADDRESS",
                "SUPPLEMENTAL_LOCATION", "CITY_NAME", "COUNTY_NAME", "FIPS_CODE", "STATE_CODE", "STATE_NAME",
                "COUNTRY_NAME", "POSTAL_CODE", "LAST_REPORTED_DATE", "STD_NAME", "LOCATION_DESCRIPTION",
                "CREATE_DATE", "UPDATE_DATE", "USER_ID", "USER_COMMENT", "REFRESH_DATE", "SOURCE_OF_DATA"]
FACILITY_HEAD = ["FRS_FACILITY_DETAIL_REPORT_URL", "REGISTRY_ID", "PRIMARY_NAME", "LOCATION_ADDRESS",
                 "SUPPLEMENTAL_LOCATION", "CITY_NAME", "COUNTY_NAME", "FIPS_CODE", "STATE_CODE", "POSTAL_CODE",
                 "LOCATION_DESCRIPTION", "CREATE_DATE", "UPDATE_DATE", "PGM_SYS_ACRNMS", "LATITUDE83",
                 "LONGITUDE83", "CONVEYOR", "COLLECT_DESC", "ACCURACY_VALUE", "REF_POINT_DESC", "HDATUM_DESC",
                 "SOURCE_DESC"]
NAICS_HEAD = ["REGISTRY_ID", "PGM_SYS_ACRNM", "PGM_SYS_ID", "INTEREST_TYPE", "NAICS_CODE", "PRIMARY_INDICATOR",
              "CODE_DESCRIPTION"]
BROILERS, HOGS, DAIRY = ("BROILERS AND OTHER MEAT TYPE CHICKEN PRODUCTION.", "HOG AND PIG FARMING.",
                         "DAIRY CATTLE AND MILK PRODUCTION.")


@pytest.fixture(autouse=True)
def _direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def interest(reg, pid, status, created="18-AUG-15", updated="", reported="", acr="NPDES", kind=CAFO):
    return {"REGISTRY_ID": reg, "PGM_SYS_ACRNM": acr, "PGM_SYS_ID": pid, "INTEREST_TYPE": kind,
            "FED_STATE_CODE": "FEDERAL", "START_DATE": "", "START_DATE_QUALIFIER": "", "END_DATE": "",
            "END_DATE_QUALIFIER": "", "SOURCE_OF_DATA": "ICIS", "LAST_REPORTED_DATE": reported,
            "CREATE_DATE": created, "UPDATE_DATE": updated, "ACTIVE_STATUS": status}


def program(reg, pid, name, address, city="EXAMPLETON", county="EXAMPLE", fips="AL999", zip_code="36000"):
    return {"PGM_SYS_ACRNM": "NPDES", "PGM_SYS_ID": pid, "REGISTRY_ID": reg, "PRIMARY_NAME": name,
            "LOCATION_ADDRESS": address, "SUPPLEMENTAL_LOCATION": "Example supplemental note", "CITY_NAME": city,
            "COUNTY_NAME": county, "FIPS_CODE": fips, "STATE_CODE": "AL", "STATE_NAME": "ALABAMA",
            "COUNTRY_NAME": "USA", "POSTAL_CODE": zip_code, "LAST_REPORTED_DATE": "16-SEP-26", "STD_NAME": "",
            "LOCATION_DESCRIPTION": "Example location description", "CREATE_DATE": "26-AUG-09", "UPDATE_DATE": "",
            "USER_ID": "REFRESH", "USER_COMMENT": "", "REFRESH_DATE": "07-OCT-26", "SOURCE_OF_DATA": "NPDES"}


def facility(reg, name, lat="", lon="", method="", ref="", address="Example Contact"):
    return {"FRS_FACILITY_DETAIL_REPORT_URL": f"https://example.org/frs/{reg}", "REGISTRY_ID": reg,
            "PRIMARY_NAME": name, "LOCATION_ADDRESS": address, "SUPPLEMENTAL_LOCATION": "",
            "CITY_NAME": "OTHERTOWN", "COUNTY_NAME": "OTHER COUNTY", "FIPS_CODE": "01999", "STATE_CODE": "AL",
            "POSTAL_CODE": "36999", "LOCATION_DESCRIPTION": "Example location description",
            "CREATE_DATE": "01-MAR-00", "UPDATE_DATE": "", "PGM_SYS_ACRNMS": "NPDES:ALA999001",
            "LATITUDE83": lat, "LONGITUDE83": lon, "CONVEYOR": "FRS-GEOCODE" if method else "ICIS",
            "COLLECT_DESC": method, "ACCURACY_VALUE": "50", "REF_POINT_DESC": ref, "HDATUM_DESC": "NAD83",
            "SOURCE_DESC": ""}


def naics(pid, code, text, kind=CAFO):
    return {"REGISTRY_ID": "110099990000", "PGM_SYS_ACRNM": "NPDES", "PGM_SYS_ID": pid, "INTEREST_TYPE": kind,
            "NAICS_CODE": code, "PRIMARY_INDICATOR": "SECONDARY", "CODE_DESCRIPTION": text}


R1, R2, R3, R4, R5, R7, R8, R9, R10, R11, R12, R13 = (f"1100999900{n:02d}" for n in
                                                      (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13))
INTEREST_ROWS = [
    interest(R1, "ALA999001", "EFFECTIVE", "18-AUG-15", "09-AUG-16"),
    interest(R1, "ALA999001", "EFFECTIVE", kind="ICIS-NPDES NON-MAJOR"),          # another interest: not read
    interest(R2, "ALA999002", "ADMIN CONTINUED", "06-JUN-18"),
    interest(R3, "ALA999003", "EXPIRED", "10-NOV-15", "03-SEP-16", "16-SEP-26"),
    interest(R4, "ALA999004", "PENDING"),
    interest(R5, "ALA999005", "TERMINATED"),
    interest(R1, "ALA999006", "", "12-NOV-26"),                                    # shares R1's site
    interest(R7, "ALAD99007", "EXPIRED"),
    interest(R8, "ALA999008", "EXPIRED"),
    interest(R9, "ALA-99909", "EXPIRED"),                                          # a key outside its pattern
    interest(R10, "ALA999010", "EXPIRED"),
    interest(R10, "ALA999010", "EFFECTIVE"),                                       # rows that disagree
    interest(R11, "ALA999011", "EXPIRED"),
    interest(R11, "ALA999011", "EXPIRED"),                                         # a repeated row: one
    interest(R12, "ALA999012", "EFFECTIVE"),
    interest(R13, "ALA999013", "EXPIRED"),
    interest("110099990099", "AL9999999", "EFFECTIVE", acr="AIR"),                 # another program system
]
PROGRAM_ROWS = [
    program(R1, "ALA999001", "EXAMPLE RIDGE POULTRY FARM", "100 EXAMPLE ROAD, EXAMPLETON AL 36000"),
    program(R2, "ALA999002", "SAMPLE HOLLOW FARM", "200 SAMPLE LANE", city="SAMPLEVILLE", county="", fips=""),
    program(R3, "ALA999003", "EXAMPLE DAIRY", "EXAMPLE PERSON"),
    program(R4, "ALA999004", "EXAMPLE PINES FARM", "UNKNOWN"),
    program(R5, "ALA999005", "EXAMPLE BEND FARM", "P.O. BOX 12"),
    program(R1, "ALA999006", "EXAMPLE RIDGE HOG FARM", "100 EXAMPLE ROAD, EXAMPLETON, AL 36000"),
    program(R7, "ALAD99007", "", "DR EXAMPLE PERSON"),
    program(R9, "ALA-99909", "EXAMPLE NINE FARM", "900 EXAMPLE ROAD"),
    program(R10, "ALA999010", "EXAMPLE TEN FARM", "1000 EXAMPLE ROAD"),
    program(R11, "ALA999011", "EXAMPLE ELEVEN FARM", "PROMISE LANE"),
    program(R11, "ALA999011", "EXAMPLE ELEVEN FARM", "PROMISE LANE"),
    program(R12, "ALA999012", "EXAMPLE TWELVE FARM", "300 EXAMPLE HIGHWAY, OTHERTOWN AL 36002"),
    program(R13, "ALA999013", "EXAMPLE FARM 555-555-0101", "1300 EXAMPLE ROAD"),
    {**program("110099990099", "AL9999999", "EXAMPLE AIR SITE", "1 AIR ROAD"), "PGM_SYS_ACRNM": "AIR"},
]
FACILITY_ROWS = [
    facility(R1, "EXAMPLE RIDGE FARMS", "32.512345", "-86.512345", HOUSE, ENTRANCE,
             "100 EXAMPLE ROAD, EXAMPLETON AL 36000"),
    facility(R2, "SAMPLE HOLLOW", "33.1", "-87.1"),
    facility(R3, "EXAMPLE DAIRY SITE", "31.5", "-85.5", "", CENTER),
    facility(R4, "EXAMPLE PINES"),
    facility(R5, "EXAMPLE BEND", "31.2", "-86.2", "ZIP CODE-CENTROID", ENTRANCE),
    facility(R7, "EXAMPLE SITE FARM", "34.1", "-87.9", "UNKNOWN", "ACRES POINTS NOT REPRESENTED BY 101-107"),
    facility(R8, "EXAMPLE EIGHT SITE", "34.2", "-86.8", "UNKNOWN", ENTRANCE),
    facility(R9, "EXAMPLE NINE SITE", "34.3", "-86.3"),
    facility(R10, "EXAMPLE TEN SITE", "34.4", "-86.4"),
    facility(R11, "EXAMPLE ELEVEN SITE", "0", "0"),
    facility(R12, "EXAMPLE TWELVE SITE", "40.0", "-86.5", "GPS CODE (PSEUDO RANGE) STANDARD POSITION", ENTRANCE),
    facility(R13, "EXAMPLE THIRTEEN SITE", "32.9", "-86.9"),
]
NAICS_ROWS = [
    naics("ALA999001", "112320", BROILERS),
    naics("ALA999002", "112320", BROILERS), naics("ALA999002", "112210", HOGS),
    naics("ALA999003", "112120", DAIRY),
    naics("ALA999003", "112210", HOGS, kind="ICIS-NPDES NON-MAJOR"),             # another interest: not read
    naics("ALA999006", "112210", HOGS),
    naics("ALA999008", "311615", "POULTRY PROCESSING."),
    naics("ALA999011", "112320", BROILERS), naics("ALA999011", "112320", BROILERS),
]


def csv_bytes(head, rows) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=head, quoting=csv.QUOTE_ALL, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue().encode("utf-8")


def members(interest_rows=None, program_rows=None, facility_rows=None, naics_rows=None) -> dict:
    """The archive's members: the four the reader reads, and the contact members it never opens."""
    return {
        "AL_ALTERNATIVE_NAME_FILE.CSV": csv_bytes(["REGISTRY_ID", "ALTERNATIVE_NAME"],
                                                  [{"REGISTRY_ID": R1, "ALTERNATIVE_NAME": "Example Alternate Name"}]),
        "AL_CONTACT_FILE.CSV": csv_bytes(["REGISTRY_ID", "FULL_NAME", "PHONE_NUMBER", "EMAIL_ADDRESS"],
                                         [{"REGISTRY_ID": R1, "FULL_NAME": "Example Contact",
                                           "PHONE_NUMBER": "555-555-0102",
                                           "EMAIL_ADDRESS": "example.contact@example.org"}]),
        AL.INTEREST: csv_bytes(INTEREST_HEAD, INTEREST_ROWS if interest_rows is None else interest_rows),
        AL.FACILITY: csv_bytes(FACILITY_HEAD, FACILITY_ROWS if facility_rows is None else facility_rows),
        "AL_MAILING_ADDRESS_FILE.CSV": csv_bytes(["REGISTRY_ID", "MAILING_ADDRESS"],
                                                 [{"REGISTRY_ID": R1, "MAILING_ADDRESS": "100 MAIL ROAD"}]),
        AL.NAICS: csv_bytes(NAICS_HEAD, NAICS_ROWS if naics_rows is None else naics_rows),
        "AL_ORGANIZATION_FILE.CSV": csv_bytes(["REGISTRY_ID", "ORG_NAME"],
                                              [{"REGISTRY_ID": R1, "ORG_NAME": "Example Owner LLC"}]),
        AL.PROGRAM: csv_bytes(PROGRAM_HEAD, PROGRAM_ROWS if program_rows is None else program_rows),
    }


def archive(ms=None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in (members() if ms is None else ms).items():
            z.writestr(name, body)
    return buf.getvalue()


def with_wrong_crc(data: bytes, name: str) -> bytes:
    """The archive with the central directory's CRC-32 of one member changed."""
    b = bytearray(data)
    at = b.find(b"PK\x01\x02")
    while at >= 0:
        n_name = struct.unpack("<H", b[at + 28:at + 30])[0]
        if b[at + 46:at + 46 + n_name].decode() == name:
            crc = struct.unpack("<I", b[at + 16:at + 20])[0]
            b[at + 16:at + 20] = struct.pack("<I", crc ^ 0xFFFFFFFF)
            return bytes(b)
        at = b.find(b"PK\x01\x02", at + 46)
    raise AssertionError("member not found")


def with_flag_bits(data: bytes, name: str, bits: int) -> bytes:
    """The archive with the central directory's general purpose flags of one member or-ed with `bits`."""
    b = bytearray(data)
    at = b.find(b"PK\x01\x02")
    while at >= 0:
        n_name = struct.unpack("<H", b[at + 28:at + 30])[0]
        if b[at + 46:at + 46 + n_name].decode() == name:
            flags = struct.unpack("<H", b[at + 8:at + 10])[0]
            b[at + 8:at + 10] = struct.pack("<H", flags | bits)
            return bytes(b)
        at = b.find(b"PK\x01\x02", at + 46)
    raise AssertionError("member not found")


def rows_of(name, rows):
    """The rows as the reader's member reading keeps them: its columns only."""
    return [{c: r[c] for c in AL.COLUMNS[name]} for r in rows]


def build(interest_rows=None, program_rows=None, facility_rows=None, naics_rows=None):
    recs, dropped, notes, withheld, stated = AL.build(
        rows_of(AL.INTEREST, copy.deepcopy(INTEREST_ROWS if interest_rows is None else interest_rows)),
        rows_of(AL.PROGRAM, copy.deepcopy(PROGRAM_ROWS if program_rows is None else program_rows)),
        rows_of(AL.FACILITY, copy.deepcopy(FACILITY_ROWS if facility_rows is None else facility_rows)),
        rows_of(AL.NAICS, copy.deepcopy(NAICS_ROWS if naics_rows is None else naics_rows)), AT,
        "2026-12-08T14:28:47Z")
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld, stated


class Host:
    """EPA's host: a range request for the first byte answered 206 (or `probe_status`) with Last-Modified; a GET of the
    whole archive answered 200 (or `status`). `fail` answers the first request with that status, once. A redirect
    status carries a Location; the host follows it to the archive's own answer, as a transport does, only when the
    request allows redirects (each status answered is in `answered`)."""

    def __init__(self, data=None, modified=MODIFIED, status=200, probe_status=206, fail=None):
        self.data = archive() if data is None else data
        self.modified, self.status, self.probe_status, self.fail = modified, status, probe_status, fail
        self.calls, self.answered, self.allowed = [], [], []

    def __call__(self, url, headers=None, **kw):
        h = dict(headers or {})
        self.calls.append(h)
        self.allowed.append(kw.get("allow_redirects", True))
        assert url == AL.ZIP_URL
        r = requests.Response()
        r.url = url
        ranged = h.get("Range") == "bytes=0-0"
        status = self.probe_status if ranged else self.status
        if self.fail:
            status, self.fail = self.fail, None
        self.answered.append(status)
        if status in (301, 302, 307, 308) and kw.get("allow_redirects", True):
            status = 206 if ranged else 200     # followed to the archive itself
            self.answered.append(status)
        r.status_code = status
        r._content = self.data[:1] if ranged and status == 206 else self.data
        r._content_consumed = True
        r.headers = CaseInsensitiveDict({"Content-Type": "application/zip",
                                         **({"Last-Modified": self.modified} if self.modified else {}),
                                         **({"Content-Range": f"bytes 0-0/{len(self.data)}"} if ranged else {}),
                                         **({"Location": "https://example.org/moved.zip"} if status in (
                                             301, 302, 307, 308) else {})})
        return r


def ctx(host, cap=30):
    return base.Context(source_id=AL.SOURCE_ID, read_at=AT, meter=base.Meter(cap), get=host, sleep=lambda s: None)


def run(host, state: Path) -> dict:
    return base.run_source(AL, ctx(host), state)


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for k, x in v.items():
            yield k
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


# ------------------------------------------------------------------ the rows chosen and the count check

def test_one_record_per_registration_id_and_the_count_check():
    recs, dropped, notes, withheld, stated = build()
    assert sorted(recs) == ["ALA999001", "ALA999002", "ALA999003", "ALA999004", "ALA999005", "ALA999006",
                            "ALA999008", "ALA999011", "ALA999012", "ALA999013", "ALAD99007"]
    assert dropped == {"key outside its pattern": 1, "registrations whose rows disagree": 1}
    assert withheld == ["ALA999010"]
    # every distinct id of the interest under the NPDES program system is accounted for; the AIR row is not one
    assert stated == 13 == len(recs) + sum(dropped.values())
    assert notes["concentrated animal feeding operation interests of another program system, not read"] == 1
    r = recs["ALA999001"]
    assert (r["operation_id"], r["source_id"], r["state"]) == ("us-epa-frs-al-cafo:ALA999001", "us-epa-frs-al-cafo",
                                                              "AL")
    for rec in recs.values():
        check_operation(rec)
        assert list(rec) == [k for k in KEYS if k in rec]
        assert rec["permits"] == [] and "npdes_permit" not in rec["link_ids"]
        assert rec["animals_as_written"] == [] and rec["record_url"] is None


def test_a_key_outside_its_pattern_is_counted_and_never_named():
    recs, dropped, notes, withheld, _ = build()
    assert "ALA-99909" not in recs and "ALA-99909" not in withheld
    assert not [s for r in recs.values() for s in strings(r) if "99909" in s or "NINE" in s]


def test_rows_of_one_id_that_disagree_are_withheld_and_identical_rows_are_one():
    recs, _d, _n, withheld, _s = build()
    assert withheld == ["ALA999010"] and "ALA999010" not in recs
    assert recs["ALA999011"]["name_as_written"] == "EXAMPLE ELEVEN FARM"         # two identical program rows
    assert recs["ALA999011"]["type_as_written"] == BROILERS                       # two identical NAICS rows
    # two program rows that differ in a field the record uses
    p = PROGRAM_ROWS + [program(R1, "ALA999001", "EXAMPLE RIDGE POULTRY FARMS", "100 EXAMPLE ROAD")]
    assert "ALA999001" in build(program_rows=p)[3]
    # rows that differ only in a column the reader never reads are one
    p = PROGRAM_ROWS + [{**PROGRAM_ROWS[0], "REFRESH_DATE": "08-OCT-26"}]
    assert "ALA999001" not in build(program_rows=p)[3]
    # a program row of another registry site
    p = [dict(r, REGISTRY_ID=R2) if r["PGM_SYS_ID"] == "ALA999003" else r for r in PROGRAM_ROWS]
    assert "ALA999003" in build(program_rows=p)[3]
    # two facility rows of the site that disagree: both registrations of the site are withheld
    f = FACILITY_ROWS + [facility(R1, "EXAMPLE RIDGE FARMS", "32.6", "-86.512345", HOUSE, ENTRANCE)]
    assert {"ALA999001", "ALA999006"} <= set(build(facility_rows=f)[3])
    # one NAICS code with two descriptions
    n = NAICS_ROWS + [naics("ALA999001", "112320", "BROILERS.")]
    assert "ALA999001" in build(naics_rows=n)[3]


# ------------------------------------------------------------------ status

@pytest.mark.parametrize("word,status", [("EFFECTIVE", "in_force"), ("ADMIN CONTINUED", "in_force"),
                                         ("PENDING", "not_in_force"), ("EXPIRED", "not_in_force"),
                                         ("TERMINATED", "not_in_force")])
def test_each_status_in_epas_words_and_whether_it_is_in_force(word, status):
    rows = [interest(R1, "ALA999001", word)]
    recs = build(interest_rows=rows)[0]
    assert (recs["ALA999001"]["status_as_written"], recs["ALA999001"]["norm"]["status"]) == (word, status)


def test_a_blank_status_is_not_stated_with_no_words():
    r = build()[0]["ALA999006"]
    assert (r["status_as_written"], r["norm"]["status"]) == (None, "not_stated")


@pytest.mark.parametrize("acr", ["NPDES", "AIR"])
def test_any_other_status_word_fails_the_read_on_any_row_of_the_interest(acr):
    rows = INTEREST_ROWS + [interest(R4, "ALA999004", "ACTIVE", acr=acr)]
    with pytest.raises(base.UnknownWord):
        build(interest_rows=rows)
    # a row of another interest type is not the interest: its word decides nothing
    rows = INTEREST_ROWS + [interest(R4, "ALA999004", "ACTIVE", kind="ICIS-NPDES NON-MAJOR")]
    assert "ALA999004" in build(interest_rows=rows)[0]


def test_no_status_is_made_from_a_date():
    r = build()[0]["ALA999001"]
    assert r["norm"]["status"] == "in_force" and r["dates_as_written"] == {"Create date": "2015-08-18",
                                                                          "Update date": "2016-08-09"}


# ------------------------------------------------------------------ name, address, county

def test_the_name_is_the_programs_for_the_id_else_the_registry_sites():
    recs, _d, notes, _w, _s = build()
    assert recs["ALA999001"]["name_as_written"] == "EXAMPLE RIDGE POULTRY FARM"
    assert recs["ALA999006"]["name_as_written"] == "EXAMPLE RIDGE HOG FARM"        # the same site, its own name
    assert recs["ALAD99007"]["name_as_written"] == "EXAMPLE SITE FARM"             # the program's name is blank
    assert recs["ALA999008"]["name_as_written"] == "EXAMPLE EIGHT SITE"            # no program row
    assert recs["ALA999013"]["name_as_written"] == "EXAMPLE THIRTEEN SITE"         # the program's name was contact text
    assert notes["names from the registry site's record (no program name)"] == 3
    assert notes["registrations with no program row"] == 1
    assert notes["registrations that share their registry site with another"] == 2


def test_the_address_keeps_the_street_part_before_the_rows_own_town_state_and_zip():
    recs, _d, notes, _w, _s = build()
    assert (recs["ALA999001"]["address_as_written"], recs["ALA999001"]["town_as_written"]) == (
        "100 EXAMPLE ROAD", "EXAMPLETON")
    assert recs["ALA999006"]["address_as_written"] == "100 EXAMPLE ROAD"           # a comma after the town
    assert recs["ALA999002"]["address_as_written"] == "200 SAMPLE LANE"
    assert notes["addresses that ended with the row's own town, state and ZIP code, kept to the street part"] == 2
    assert AL.street_part(", EXAMPLETON AL 36000", "EXAMPLETON", "AL", "36000") is None
    assert AL.street_part("1 A RD,  exampleton  al 36000", "EXAMPLETON", "AL", "36000") == "1 A RD"
    assert AL.street_part("1 A RD, EXAMPLETON AL 36000", "EXAMPLETON", "AL", "") is None
    for r in recs.values():
        assert r["address_basis"] == ("location" if r["address_as_written"] else None)


def _with_address(pid, text):
    return [dict(r, LOCATION_ADDRESS=text) if r["PGM_SYS_ID"] == pid else r for r in PROGRAM_ROWS]


def test_an_address_that_ends_with_another_town_is_kept_whole_and_the_record_has_no_town():
    other = "addresses that ended with a town other than the row's, kept whole with no town"
    recs, _d, notes, _w, _s = build()
    r = recs["ALA999012"]                       # the cell names OTHERTOWN; the row's town is EXAMPLETON
    assert (r["address_as_written"], r["town_as_written"]) == ("300 EXAMPLE HIGHWAY, OTHERTOWN AL 36002", None)
    assert notes[other] == 1
    assert recs["ALA999001"]["town_as_written"] == "EXAMPLETON"
    # a ZIP code of five and four digits, one cut short, none, a comma after the town, and another case
    for text in ("300 EXAMPLE HIGHWAY, OTHERTOWN AL 36002-1234", "300 EXAMPLE HIGHWAY, OTHERTOWN AL 360",
                 "300 EXAMPLE HIGHWAY, OTHERTOWN, AL", "300 EXAMPLE HIGHWAY, Othertown, al 36002"):
        recs, _d, notes, _w, _s = build(program_rows=_with_address("ALA999012", text))
        assert (recs["ALA999012"]["address_as_written"], recs["ALA999012"]["town_as_written"]) == (text, None), text
        assert notes[other] == 1, text
    # the row's own town with another ZIP code: kept whole, the town kept, not counted
    text = "300 EXAMPLE HIGHWAY, exampleton AL 36099"
    recs, _d, notes, _w, _s = build(program_rows=_with_address("ALA999012", text))
    assert (recs["ALA999012"]["address_as_written"], recs["ALA999012"]["town_as_written"]) == (text, "EXAMPLETON")
    assert other not in notes
    # a name before another town's ending is no address
    recs, _d, notes, _w, _s = build(program_rows=_with_address("ALA999012", "EXAMPLE PERSON, OTHERTOWN AL 36002"))
    assert (recs["ALA999012"]["address_as_written"], recs["ALA999012"]["town_as_written"]) == (None, None)
    assert notes["addresses with no digit and no road word, left out"] == 3 and notes[other] == 1
    assert AL.town_ending("1 A RD, OTHERTOWN, AL 36002") == ("1 A RD", "OTHERTOWN")
    assert AL.town_ending("1 A RD, OTHERTOWN GA 36002") is None and AL.town_ending("1 A RD OTHERTOWN AL 36002") is None
    assert AL.town_ending("100 EXAMPLE ROAD") is None and AL.town_ending(None) is None


def test_an_address_with_no_digit_and_no_road_word_is_no_address():
    recs, _d, notes, _w, _s = build()
    r = recs["ALA999003"]                       # a person's name written where the address goes
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"]) == (None, None, "EXAMPLETON")
    assert recs["ALAD99007"]["address_as_written"] is None                         # "DR" opening a name
    assert recs["ALA999011"]["address_as_written"] == "PROMISE LANE"               # a road word after the first word
    assert notes["addresses with no digit and no road word, left out"] == 2
    # the rule reads the street part a record would carry: a name before the row's own town, state and ZIP
    p = [dict(r, LOCATION_ADDRESS="EXAMPLE PERSON, EXAMPLETON AL 36000") if r["PGM_SYS_ID"] == "ALA999001" else r
         for r in PROGRAM_ROWS]
    recs, _d, notes, _w, _s = build(program_rows=p)
    assert recs["ALA999001"]["address_as_written"] is None
    assert notes["addresses with no digit and no road word, left out"] == 3
    assert notes["addresses that ended with the row's own town, state and ZIP code, kept to the street part"] == 1
    for text, ok in (("CR67", True), ("1 MILE NORTH OF EXAMPLETON", True), ("CENTER RIDGE ROAD", True),
                     ("CLARK RD SW", True), ("LANE SWITCH ROAD", True), ("EXAMPLE COUNTY", False),
                     ("SOME WHERE IN THE COUNTY", False), ("ROAD", False), ("DR EXAMPLE", False), ("", False),
                     (None, False)):
        assert AL.is_address(text) is ok, text


def test_a_placeholder_and_a_post_office_box_are_left_out_by_the_shared_rules():
    recs = build()[0]
    assert recs["ALA999004"]["address_as_written"] is None and recs["ALA999004"]["town_as_written"] == "EXAMPLETON"
    assert recs["ALA999005"]["address_as_written"] is None and recs["ALA999005"]["town_as_written"] == "EXAMPLETON"


def test_county_name_and_fips_code_as_given_and_the_registry_id():
    recs = build()[0]
    assert recs["ALA999001"]["county_as_written"] == "EXAMPLE"
    assert recs["ALA999001"]["link_ids"] == {"frs_id": R1, "county_code": "AL999"}
    assert recs["ALA999002"]["county_as_written"] is None and recs["ALA999002"]["link_ids"] == {"frs_id": R2}
    # the facility file's own address, county and code are never read
    assert not [s for r in recs.values() for s in strings(r) if s in ("OTHER COUNTY", "01999", "36999")]
    rows = [dict(r, REGISTRY_ID="1100999") if r["PGM_SYS_ID"] == "ALA999004" else r for r in INTEREST_ROWS]
    p = [dict(r, REGISTRY_ID="1100999", FIPS_CODE="999") if r["PGM_SYS_ID"] == "ALA999004" else r for r in PROGRAM_ROWS]
    assert build(interest_rows=rows, program_rows=p)[0]["ALA999004"]["link_ids"] == {}


# ------------------------------------------------------------------ the point

def test_the_point_and_the_registrys_own_words_for_it():
    recs, _d, notes, _w, _s = build()
    r = recs["ALA999001"]
    assert (r["lat"], r["lon"], r["point_basis"], r["point_words"], r["point_method_as_written"]) == (
        32.512345, -86.512345, "address_match", ENTRANCE, HOUSE)
    assert (recs["ALA999006"]["lat"], recs["ALA999006"]["point_basis"]) == (32.512345, "address_match")
    r = recs["ALA999002"]                       # no words: the registry does not say what the point marks
    assert (r["lat"], r["point_basis"], r["point_words"], r.get("point_method_as_written")) == (
        33.1, "not_stated", None, None)
    assert (recs["ALA999003"]["point_basis"], recs["ALA999003"]["point_words"]) == ("site", CENTER)
    assert (recs["ALA999008"]["point_basis"], recs["ALA999008"]["point_method_as_written"]) == ("entrance", "UNKNOWN")
    r = recs["ALAD99007"]                       # a reference word outside the table
    assert (r["point_basis"], r["point_words"]) == ("not_stated", "ACRES POINTS NOT REPRESENTED BY 101-107")
    assert notes["reference point words outside the table"] == 1
    r = recs["ALA999012"]                       # a method outside the table, and a point outside the state's box
    assert (r["point_basis"], r["point_outside_box"]) == ("not_stated", True)
    assert notes["point methods outside the table"] == 1 and notes["points outside the state's box"] == 1


def test_a_centroid_is_not_the_operations_place_and_a_pair_that_is_no_point_is_none():
    recs, _d, notes, _w, _s = build()
    r = recs["ALA999005"]
    assert (r["lat"], r["lon"], r["point_basis"], r["point_method_as_written"]) == (
        None, None, "none", "ZIP CODE-CENTROID")
    assert "point_words" in r and r["point_words"] is None
    assert notes["points whose method names a centroid (no point)"] == 1
    assert (recs["ALA999011"]["lat"], recs["ALA999011"]["point_basis"]) == (None, "none")      # 0 and 0
    assert notes["points that are not a pair of numbers, or zero"] == 1
    assert (recs["ALA999004"]["lat"], recs["ALA999004"]["point_basis"]) == (None, "none")      # no point given
    assert notes["operations without a point"] == 3
    for lat, lon in (("32.5", ""), ("north", "-86.5"), ("0", "0")):
        assert AL.facility_point({"LATITUDE83": lat, "LONGITUDE83": lon}) == (None, True)
    assert AL.facility_point({"LATITUDE83": "", "LONGITUDE83": ""}) == (None, False)


R14 = "110099990014"
SITE_14 = "1400  example road, EXAMPLETON AL 36000"


def shared_site(site_address=SITE_14):
    """A registry site holding three registrations: one at the site's street, one at another address and one with no
    street address."""
    return dict(
        interest_rows=INTEREST_ROWS + [interest(R14, "ALA999014", "EFFECTIVE"), interest(R14, "ALA999015", "EFFECTIVE"),
                                       interest(R14, "ALA999016", "EFFECTIVE")],
        program_rows=PROGRAM_ROWS + [program(R14, "ALA999014", "EXAMPLE FOURTEEN FARM", "1400 Example Road"),
                                     program(R14, "ALA999015", "EXAMPLE FIFTEEN FARM",
                                             "1500 OTHER ROAD, SAMPLEVILLE AL 36010", city="SAMPLEVILLE",
                                             zip_code="36010"),
                                     program(R14, "ALA999016", "EXAMPLE SIXTEEN FARM", "EXAMPLE PERSON")],
        facility_rows=FACILITY_ROWS + [facility(R14, "EXAMPLE FOURTEEN SITE", "32.7", "-86.7", HOUSE, ENTRANCE,
                                                site_address)])


def test_a_registration_at_another_address_than_its_shared_registry_sites_gets_no_point():
    recs, _d, notes, _w, _s = build(**shared_site())
    r = recs["ALA999014"]                       # the site's street, case and spacing folded: the site's point
    assert (r["lat"], r["lon"], r["point_basis"], r["address_as_written"]) == (32.7, -86.7, "address_match",
                                                                               "1400 Example Road")
    r = recs["ALA999015"]                       # another address on the same site: no point
    assert (r["lat"], r["lon"], r["point_basis"], r["point_words"], r.get("point_method_as_written")) == (
        None, None, "none", None, None)
    assert r["address_as_written"] == "1500 OTHER ROAD" and r["town_as_written"] == "SAMPLEVILLE"
    assert notes["registrations sharing a registry site at another address, no point"] == 1
    assert notes["registrations that share their registry site with another"] == 5
    assert recs["ALA999016"]["lat"] == 32.7     # no street address to compare: the site's point
    # the facility row's address is compared, never kept
    assert not [s for rec in recs.values() for s in strings(rec) if "1400  example" in s or s == SITE_14]
    # a registration alone on its site keeps the site's point whatever the site's address (ALA999002's is a name)
    assert recs["ALA999002"]["lat"] == 33.1
    # the default rows: two registrations of R1 at the site's street keep its point
    assert recs["ALA999006"]["lat"] == recs["ALA999001"]["lat"] == 32.512345
    # a site's address with no street to compare (a name): every registration keeps the point
    recs, _d, notes, _w, _s = build(**shared_site("EXAMPLE OWNER"))
    assert recs["ALA999015"]["lat"] == 32.7
    assert "registrations sharing a registry site at another address, no point" not in notes


@pytest.mark.parametrize("method,ref,basis", [
    ("ADDRESS MATCHING-HOUSE NUMBER", CENTER, "address_match"),
    ("ADDRESS MATCHING-BLOCK FACE", ENTRANCE, "address_match"),
    ("ADDRESS MATCHING-NEAREST INTERSECTION", ENTRANCE, "address_match"),
    ("ADDRESS MATCHING-HOUSE NUMBER", "", "address_match"),
    ("", ENTRANCE, "entrance"), ("", CENTER, "site"), ("UNKNOWN", CENTER, "site"), ("", "", "not_stated"),
    ("UNKNOWN", "", "not_stated"), ("ADDRESS MATCHING-HOUSE NUMBER", "PLANT ENTRANCE (GENERAL)", "not_stated"),
    ("INTERPOLATION-PHOTO", ENTRANCE, "not_stated"), ("ZIP CODE-CENTROID", CENTER, "none"),
    ("CENSUS BLOCK-1990-CENTROID", "", "none")])
def test_the_point_basis_tables(method, ref, basis):
    assert AL.point_basis(method or None, ref or None) == basis


# ------------------------------------------------------------------ dates, type, family

def test_the_interests_dates_written_year_month_day_under_the_documentations_names():
    recs, _d, notes, _w, _s = build()
    assert recs["ALA999003"]["dates_as_written"] == {"Create date": "2015-11-10", "Update date": "2016-09-03",
                                                     "Last reported date": "2026-09-16"}
    assert recs["ALA999002"]["dates_as_written"] == {"Create date": "2018-06-06"}
    assert "dates kept as written" not in notes
    # the program row's own dates are never read
    assert not [s for r in recs.values() for s in strings(r)
                if s in ("26-AUG-09", "07-OCT-26", "2009-08-26", "2026-10-07")]


def test_a_date_with_no_such_day_or_a_year_after_the_reads_is_kept_as_written_and_counted():
    rows = [interest(R1, "ALA999001", "EFFECTIVE", "18-AUG-15", "31-FEB-20", "01-JAN-99")]
    recs, _d, notes, _w, _s = build(interest_rows=rows)
    assert recs["ALA999001"]["dates_as_written"] == {"Create date": "2015-08-18", "Update date": "31-FEB-20",
                                                     "Last reported date": "01-JAN-99"}
    assert notes["dates kept as written"] == 2
    year = int(AT[:4])
    assert AL.date_in_words("18-AUG-15", year) == ("2015-08-18", True)
    assert AL.date_in_words("29-FEB-24", year) == ("2024-02-29", True)
    assert AL.date_in_words(f"24-DEC-{year % 100:02d}", year) == (f"{year}-12-24", True)
    for v in ("31-FEB-20", "01-JAN-99", f"01-JAN-{year % 100 + 1:02d}", "18-AUX-15", "2015-08-18", "18-AUG-2015"):
        assert AL.date_in_words(v, year) == (v, False), v
    assert AL.date_in_words(" ", year) == (None, True) and AL.date_in_words(None, year) == (None, True)


def test_the_industry_as_the_file_gives_it_and_the_family_from_its_code():
    recs = build()[0]
    assert (recs["ALA999001"]["type_as_written"], recs["ALA999001"]["norm"]["family"]) == (BROILERS, "poultry")
    r = recs["ALA999002"]                       # two codes: each description, in the order of their codes
    assert (r["type_as_written"], r["types_as_written"], r["norm"]["family"]) == (None, [HOGS, BROILERS], "mixed")
    assert (recs["ALA999003"]["type_as_written"], recs["ALA999003"]["norm"]["family"]) == (DAIRY, "cattle")
    assert (recs["ALA999006"]["norm"]["family"]) == "swine"
    # a code outside the animal production groups: kept as written, family not stated
    assert (recs["ALA999008"]["type_as_written"], recs["ALA999008"]["norm"]["family"]) == (
        "POULTRY PROCESSING.", "not_stated")
    # no NAICS row of the interest (the other interest's row is not read)
    assert (recs["ALA999004"]["type_as_written"], recs["ALA999004"]["norm"]["family"]) == (None, "not_stated")
    assert all(r["norm"]["class_as_listed"] is None for r in recs.values())
    assert AL.family(["112410"]) == AL.family(["112511"]) == AL.family(["112920"]) == "other"
    assert AL.family(["112111", "112130"]) == "cattle" and AL.family(["1123"]) == "not_stated"


# ------------------------------------------------------------------ contact text and the members never opened

def test_contact_text_is_left_blank_and_counted_and_no_contact_value_is_read():
    recs, _d, notes, _w, _s = build()
    assert notes[base.CONTACT_NOTE] == 1
    found = [s for r in recs.values() for s in strings(r)]
    assert not [s for s in found if any(n in s for n in NEVER) or "555" in s]


def test_contact_text_in_the_registry_sites_name_and_in_an_industry_description_is_left_blank_and_counted():
    # ALAD99007's program name is blank: the registry site's name is the fallback, here a telephone-like value
    f = [dict(r, PRIMARY_NAME="555-555-0199") if r["REGISTRY_ID"] == R7 else r for r in FACILITY_ROWS]
    n = NAICS_ROWS + [naics("ALA999004", "112320", "CALL 555-555-0198")]
    recs, _d, notes, _w, _s = build(facility_rows=f, naics_rows=n)
    assert recs["ALAD99007"]["name_as_written"] is None
    r = recs["ALA999004"]
    assert (r["type_as_written"], r.get("types_as_written"), r["norm"]["family"]) == (None, None, "poultry")
    assert notes[base.CONTACT_NOTE] == 3        # ALA999013's program name, the site's name, the description
    assert not [s for rec in recs.values() for s in strings(rec) if "555" in s]


def test_only_the_four_members_are_opened(tmp_path, monkeypatch):
    opened = []
    real = zipfile.ZipFile.open

    def spy(self, name, mode="r", *a, **kw):
        if mode == "r":
            opened.append(name.filename if isinstance(name, zipfile.ZipInfo) else name)
        return real(self, name, mode, *a, **kw)
    host = Host()                               # the archive is packed before the spy
    monkeypatch.setattr(zipfile.ZipFile, "open", spy)
    entry = run(host, tmp_path)
    assert entry["last_run"]["outcome"] == "accepted"
    assert sorted(set(opened)) == sorted([AL.INTEREST, AL.PROGRAM, AL.FACILITY, AL.NAICS])


# ------------------------------------------------------------------ the archive

def read(host):
    c = ctx(host)
    return AL.read(c, AL.probe(c)), c


def test_a_whole_read_from_the_archive():
    res, c = read(Host())
    assert (res.stated_count, res.rows_read, len(res.records)) == (13, 15, 11)   # two rows repeated
    assert res.source_updated == "2026-12-08T14:28:47Z" and c.meter.requests == 2
    assert res.withheld == ["ALA999010"]


def test_a_member_whose_check_sum_differs_fails_the_read():
    for name in (AL.PROGRAM, AL.INTEREST):
        with pytest.raises(base.ReadError) as e:
            read(Host(data=with_wrong_crc(archive(), name)))
        assert e.value.kind == "malformed"
    # a member the reader never opens is never checked
    read(Host(data=with_wrong_crc(archive(), "AL_CONTACT_FILE.CSV")))


def test_a_member_encrypted_or_packed_in_another_form_fails_the_read():
    with pytest.raises(base.ReadError) as e:
        read(Host(data=with_flag_bits(archive(), AL.PROGRAM, 0x1)))
    assert e.value.kind == "malformed"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in members().items():
            z.writestr(name, body, compress_type=zipfile.ZIP_BZIP2 if name == AL.NAICS else None)
    with pytest.raises(base.ReadError) as e:
        read(Host(data=buf.getvalue()))
    assert e.value.kind == "malformed"
    # a member the reader never opens is never checked
    read(Host(data=with_flag_bits(archive(), "AL_CONTACT_FILE.CSV", 0x1)))


def test_a_missing_member_column_or_cell_and_a_file_that_is_not_an_archive_fail_the_read(monkeypatch):
    ms = members()
    del ms[AL.NAICS]
    with pytest.raises(base.ReadError) as e:
        read(Host(data=archive(ms)))
    assert e.value.kind == "columns"
    ms = members()
    ms[AL.FACILITY] = csv_bytes([h for h in FACILITY_HEAD if h != "REF_POINT_DESC"],
                                [{k: v for k, v in r.items() if k != "REF_POINT_DESC"} for r in FACILITY_ROWS])
    with pytest.raises(base.ReadError) as e:
        read(Host(data=archive(ms)))
    assert e.value.kind == "columns"
    ms = members()
    ms[AL.INTEREST] += b'"1","2"\n'
    with pytest.raises(base.ReadError) as e:
        read(Host(data=archive(ms)))
    assert e.value.kind == "malformed"
    with pytest.raises(base.ReadError) as e:
        read(Host(data=b"<html>not an archive</html>"))
    assert e.value.kind == "malformed"
    monkeypatch.setattr(AL, "MEMBER_MAX", 100)
    with pytest.raises(base.ReadError) as e:
        read(Host())
    assert e.value.kind == "too_large"


def test_an_archive_with_no_registration_is_empty():
    with pytest.raises(base.ReadError) as e:
        read(Host(data=archive(members(interest_rows=[interest(R1, "ALA999001", "EXPIRED", acr="AIR")]))))
    assert e.value.kind == "empty"


# ------------------------------------------------------------------ the change probe and the run

def test_the_run_reads_the_archive_and_the_change_probe_skips_an_unchanged_one(tmp_path):
    host = Host()
    entry = run(host, tmp_path)
    line = base.log_line(entry)
    assert entry["last_run"]["outcome"] == "accepted" and entry["last_run"]["count"] == 11
    assert entry["last_run"]["requests"] == 2 and len(host.calls) == 2
    assert host.calls[0]["Range"] == "bytes=0-0" and "Range" not in host.calls[1]
    assert "rows read 15 of 13 stated" in line and "keys withheld (rows disagree) ALA999010" in line
    assert "addresses left out (mail only): us-epa-frs-al-cafo:ALA999005" in line
    assert "addresses left out (a placeholder) 1" in line
    assert not [n for n in ("EXAMPLE", "Example", "555") if n in line]
    host = Host()
    entry = run(host, tmp_path)
    assert entry["last_run"]["outcome"] == "unchanged" and len(host.calls) == 1
    host = Host(modified="Tue, 08 Dec 2026 14:27:02 GMT")       # the other server's copy: read whole again
    entry = run(host, tmp_path)
    assert entry["last_run"]["outcome"] == "accepted" and len(host.calls) == 2


def test_an_archive_with_no_last_modified_is_read_whole_each_run(tmp_path):
    run(Host(modified=None), tmp_path)
    host = Host(modified=None)
    assert run(host, tmp_path)["last_run"]["outcome"] == "accepted" and len(host.calls) == 2


def test_the_probe_takes_a_whole_answer_too_and_never_reads_its_body():
    c = ctx(Host(probe_status=200))
    assert AL.probe(c) == {"source_updated": "2026-12-08T14:28:47Z"} and c.meter.bytes == 0


@pytest.mark.parametrize("status,kind", [(403, "refused"), (404, "refused"), (301, "refused")])
def test_a_refusal_fails_the_read(tmp_path, status, kind):
    host = Host(probe_status=status)
    entry = run(host, tmp_path)
    assert entry["failure"]["kind"] == kind and len(host.calls) == 1


def test_the_probe_refuses_a_redirect(tmp_path):
    host = Host(probe_status=301)
    entry = run(host, tmp_path)
    assert entry["failure"]["kind"] == "refused" and len(host.calls) == 1
    assert host.allowed == [False] and host.answered == [301]       # the probe saw the redirect and stopped
    # the same host follows a redirect for a request that allows one
    assert host(AL.ZIP_URL, headers={"Range": "bytes=0-0"}).status_code == 206 and host.answered[-2:] == [301, 206]


def test_a_server_error_is_asked_once_more_and_counted(tmp_path):
    host = Host(fail=503)
    entry = run(host, tmp_path)
    assert entry["last_run"]["outcome"] == "accepted" and entry["last_run"]["asked_twice"] == 1
    assert len(host.calls) == 3 and host.calls[0]["Range"] == host.calls[1]["Range"] == "bytes=0-0"
    host = Host(probe_status=503)
    entry = run(host, tmp_path)
    assert entry["failure"]["kind"] == "server_error" and len(host.calls) == 2


# ------------------------------------------------------------------ the source file and the registration

def test_the_source_file_says_what_the_list_is():
    reg = yaml.safe_load((ROOT / "data" / "sources" / "us-epa-frs-al-cafo.yaml").read_text())
    assert reg["id"] == AL.SOURCE_ID and reg["url"] == AL.ZIP_URL and reg["homepage"] == AL.PAGE
    assert reg["name"] == "EPA Facility Registry Service: Alabama feeding operation registrations"
    assert reg["note"] == ("The list is EPA's registry copy of the Alabama Department of Environmental Management's "
                           "feeding operation registrations, with the status EPA's copy records.")
    assert (reg["beside_epa"], reg["listed_as"], reg["cadence"], reg["states"]) == (
        True, "concentrated animal feeding operation", "weekly", ["AL"])
    assert reg["attribution"] == "U.S. Environmental Protection Agency"
    assert "335-6-7" in reg["legal_basis"] and "122.23" in reg["legal_basis"]
    assert "gives_no_status" not in reg and "lists_only_current" not in reg and "points_from_epa" not in reg


def test_the_reader_is_registered_before_epas_permit_file_and_named_by_the_weekly_run():
    assert base.READERS.index("us_epa_frs_al_cafo") < base.READERS.index("us_epa_icis_cafo")
    assert (AL.STATE, AL.VERSION) == ("AL", 2)
    wf = (ROOT / ".github" / "workflows" / "operations.yml").read_text()
    assert "us-epa-frs-al-cafo" in wf
