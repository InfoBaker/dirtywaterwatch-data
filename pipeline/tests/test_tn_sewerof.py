"""Tennessee: TDEC's per-event Sewer Overflow form (ingest/tn_sewerof.py), the copy of record behind each row of TDEC's
Events Report. The form is read from text excerpts (pypdf's layout mode keeps each answer under its question): the
operator's point, the receiving water by TDEC's segment name and id, the times, "reached water", the volume and k of n;
form events are tied to the table's rows one each way; the reader's post hook adds them to the record (a source point,
the segment's own water, the times, the answer, the document); and the committed table stays small and clean."""
import copy
import hashlib
import io
import json
import re
import zipfile
from datetime import date
from pathlib import Path

import pytest

from ingest import tn_sewerof as T
from ingest.generic import csv_json
from ingest.generic import runner as R

FIX = Path(__file__).resolve().parent / "fixtures"
FETCHED = "2026-12-06T13:00:00Z"

# version 2.0 (2026): one document, two events; the second event's receiving water wraps onto a second line
V2 = """NPDES Sewer
Overflow/Release/ByPass/Upset
Event Report
version 2.0
(Submission #: HQS-YDJV-H2P2C, version 1)
Details
Submitted       11/9/2026 (0 days ago) by Example Filer
Submission ID   HQS-YDJV-H2P2C
Facility Name   Example STP
Form Input
Permittee/Facility
Permit Number
TN0099901
Permittee Name
City of Example
Facility Name
Example STP
Has a separate initial notification of non-compliance been submitted? i.e. the 24 hour
notification?
No
Sewer Overflow Event (1 of 2)
Street: 105 Drakewood Dr
Type of Event
SSO, Wet Weather
Did the event occur during wet weather?
Yes
Date Event Began
11/04/2026
Approximate Time Event Began
01:30 pm
Date Event Ended
11/04/2026
Approximate Time Event Ended
03:30 pm
Duration (Hours)
2.00
Location
36.57616567766686,-86.47758313872636
State
TN
City
Portland
Street Address
105 Drakewood Dr
Structure/Component ID
HH109
Structure/Component
Manhole
Next Down Stream Pump Station
PHH10
Est. Volume (Gallons)
1,200
Identify the method used to quantify the discharge amount or rate.
Best Professional Judgement
Did this event reach Waters of the State?
Yes
PLEASE LOOKUP WATERBODY USING MAPPING TOOL
If you need help identifying receiving waterbodies, please access the following mapping application to
locate the waterbody. You can copy the Source_FeatureID value (ex: TN05130107006_2000) and
paste it in the Receiving Water Name below.
DWR Waterbodies Spatial Tool
Name of Receiving Water
Misc tribs to West Fork Drakes Creek from Kentucky stateline to headwaters (TN05110002008_0999)
Cause(s) of Event
High Levels of Inflow and/or Infiltration
Photos
NONE PROVIDED
11/9/2026 8:45:46 AM                                                                                     Page 1 of 3
Sewer Overflow Event (2 of 2)
Street: 101 Fawn Ct
Type of Event
Release [Sewer], Dry Weather
Date Event Began
11/04/2026
Approximate Time Event Began
08:30 am
Date Event Ended
11/05/2026
Approximate Time Event Ended
12:15 am
Duration (Hours)
15.75
Location
36.58048888406518, -86.4703558467997
Est. Volume (Gallons)
9,000
Did this event reach Waters of the State?
No
Cause(s) of Event
Blockage - Grease
Agreements and Signature(s)
SUBMISSION AGREEMENTS
I am the owner of the account used to perform the electronic submission and signature.
"""

# version 1.16 (2025): no times of day, the duration only; the segment id on its own line
V1 = """NPDES Sewer
Overflow/Release/ByPass/Upset Event
Report
version 1.16
(Submission #: HQE-9AQM-SMH56, version 1)
Permit Number
TN0099902
Permittee Name
Example Utility District
Facility Name
Example Utility District STP
Sewer Overflow Event (1 of 1)
Street: 4063 OLD HICKORY BLVD
Date Event Began
07/18/2025
Duration (Hours)
1.77
Location
36.142875,-86.9144487
Type of Event
Upset
Did this event reach Waters of the State?
Yes
Est. Volume (Gallons)
375,000
Name of Receiving Water
Cheatham Reservoir from Bordeaux Bridge to Woodland Street Bridge (downtown Nashville)
(TN05130202001_3000)
Primary Cause of Event
Switch Failure
"""

# a note TDEC's staff added after filing ends the receiving water
NOTE = """Permit Number
TN0099903
Sewer Overflow Event (1 of 1)
Street: Spring Street
Date Event Began
07/13/2026
Location
36.29193812565276,-82.46484756381018
Name of Receiving Water
Little Limestone Creek from unnamed trib just d/s of Example STP to headwaters
(TN06010108510_3000)
NOTE (CREATED)
Name of Receiving Water
The name of the receiving water (Unnamed Tributary of Little Limestone Creek) is Example Branch.
Created on 7/15/2026 10:14 AM by EXAMPLE STAFF
Cause(s) of Event
High Levels of Inflow and/or Infiltration
"""


def lines(text):
    return T.clean_lines(text)


def test_a_version_2_form_gives_each_events_point_times_water_and_answer():
    doc = T.parse_lines(lines(V2))
    assert doc["form_version"] == "2.0" and doc["submission_id"] == "HQS-YDJV-H2P2C"
    assert doc["submitted"] == "2026-11-09" and doc["permit"] == "TN0099901" and doc["facility"] == "Example STP"
    assert [(e["k"], e["n"]) for e in doc["events"]] == [(1, 2), (2, 2)]
    e = doc["events"][0]
    assert e["street"] == "105 Drakewood Dr" and e["type_as_written"] == "SSO, Wet Weather"
    assert e["location_as_written"] == "36.57616567766686,-86.47758313872636"
    assert (e["lat"], e["lon"], e["point_form"]) == (36.57616567766686, -86.47758313872636, "decimal")
    assert (e["began_date"], e["began_time"], e["ended_date"], e["ended_time"]) == \
        ("2026-11-04", "13:30", "2026-11-04", "15:30")
    assert e["volume_gal"] == 1200 and e["duration_hours"] == 2 and e["reached_water"] is True
    assert e["water_as_given"] == ("Misc tribs to West Fork Drakes Creek from Kentucky stateline to headwaters "
                                   "(TN05110002008_0999)")
    assert e["segment_id"] == "TN05110002008_0999" and e["water_name"] == "Misc tribs to West Fork Drakes Creek"
    # the page footer and the form's help text are not answers
    assert not any("Page 1 of 3" in str(v) or "mapping application" in str(v) for v in e.values())
    r = doc["events"][1]
    assert r["reached_water"] is False and r["water_as_given"] is None and r["segment_id"] is None
    assert (r["lat"], r["lon"]) == (36.58048888406518, -86.4703558467997)          # a space after the comma
    assert (r["ended_date"], r["ended_time"]) == ("2026-11-05", "00:15") and r["volume_gal"] == 9000


def test_a_version_1_form_gives_no_times_and_a_wrapped_segment_id():
    doc = T.parse_lines(lines(V1))
    assert doc["form_version"] == "1.16" and doc["permit"] == "TN0099902" and len(doc["events"]) == 1
    e = doc["events"][0]
    assert e["began_date"] == "2025-07-18" and e["began_time"] is None and e["ended_date"] is None
    assert e["reached_water"] is True and e["volume_gal"] == 375000 and e["type_as_written"] == "Upset"
    assert e["segment_id"] == "TN05130202001_3000" and e["water_name"] == "Cheatham Reservoir"


def test_a_staff_note_is_not_the_filers_answer():
    doc = T.parse_lines(lines(NOTE))
    e = doc["events"][0]
    assert e["water_as_given"] == ("Little Limestone Creek from unnamed trib just d/s of Example STP to headwaters "
                                   "(TN06010108510_3000)")
    assert e["water_name"] == "Little Limestone Creek"
    assert e["staff_note"].startswith("[Name of Receiving Water] The name of the receiving water")
    # a note with no "Created on" line ends at the next question, which is read as usual
    cut = NOTE.replace("Created on 7/15/2026 10:14 AM by EXAMPLE STAFF\n", "").replace(
        "Cause(s) of Event", "Est. Volume (Gallons)\n4,600\nCause(s) of Event")
    e = T.parse_lines(lines(cut))["events"][0]
    assert e["volume_gal"] == 4600 and e["staff_note"].endswith("is Example Branch.")


@pytest.mark.parametrize("text,name,seg", [
    ("Little West Fork from West Fork Red River to Fort Campbell STP outfall (TN05130206034_1000)",
     "Little West Fork", "TN05130206034_1000"),
    ("Nickajack Reservoir on Tennessee River (TN06020001001_1000)", "Nickajack Reservoir", "TN06020001001_1000"),
    ("Tennessee portion of Barkley Reservoir on the Cumberland River from Yellow Creek to Cheatham Dam "
     "(TN05130205015_2000)", "Barkley Reservoir", "TN05130205015_2000"),
    ("Tellico Reservoir on the Little Tennessee River Ecoregion 67f, 67g, & 67i Loudon County Monroe County "
     "(TN06010204001_1000)", "Tellico Reservoir", "TN06010204001_1000"),
    ("Greasy Rock Creek (near Sneedville) from Clinch River to headwaters (TN06010205013_0800)", "Greasy Rock Creek",
     "TN06010205013_0800"),
    ("Misc Tribs to South Fork Forked Deer River Ecoregion 74b & 65e Madison County Crockett County "
     "(TN08010205012_0999)", "Misc Tribs to South Fork Forked Deer River", "TN08010205012_0999"),
    ("Unnamed trib to North Chickamauga Creek along Grubb Road near Hixson (TN06020001067_0100)",
     "Unnamed trib to North Chickamauga Creek", "TN06020001067_0100"),
    ("Citico Creek from Nickajack Reservoir to headwaters (TN060200011240_1000)", "Citico Creek",
     "TN060200011240_1000"),
    ("Town Creek from Old Hickory Reservoir to headwaters (TN05130201001T_0200)", "Town Creek",
     "TN05130201001T_0200"),
    ("Cheatham Reservoir misc tribs Ecoregion 71f & 71h Cheatham County Davidson County (TN05130202001T_0999)",
     "Cheatham Reservoir misc tribs", "TN05130202001T_0999"),
    # the water lost or cut short in the form's list: no name, the id kept
    ("Unnamed Trib to from Trace Creek to headwaters Ecoregion 71f Humphreys County (TN06040005050_0200)", None,
     "TN06040005050_0200"),
    ("J (TN05130203003_1000)", None, "TN05130203003_1000"),
    ("Misc (TN06040001064_0999)", None, "TN06040001064_0999"),
    # the filer's own words, no segment
    ("Browns Creek", "Browns Creek", None),
])
def test_the_segments_own_water(text, name, seg):
    w = T.receiving_water(text)
    assert (w["name"], w["segment_id"], w["as_given"]) == (name, seg, text)
    assert w["why"]


def test_points_are_read_as_written_and_never_repaired():
    assert T.parse_point("36.611016442329216,-87.46236352298837") == (36.611016442329216, -87.46236352298837,
                                                                      "decimal")
    assert T.parse_point(" 35.1, -85.3 ") == (35.1, -85.3, "decimal")
    lat, lon, form = T.parse_point("36°34'12\" N, 86°28'30\" W")
    assert form == "dms" and round(lat, 4) == 36.57 and round(lon, 4) == -86.475
    assert T.parse_point("Portland, TN") is None and T.parse_point("") is None
    # the map pin then the address the form shows: the pair as written, the text left in location_as_written
    assert T.parse_point("36.27795335426688,-86.62392119388629 101 Wilmington Ct.") == (36.27795335426688,
                                                                                         -86.62392119388629, "decimal")
    assert T.parse_point("35.4535883,-86.78065500000001 401 Woodside Ave, Lewisburg, TN 37091, USA") == (
        35.4535883, -86.78065500000001, "decimal")
    assert T.parse_point("36.2259489,-83.3119401 0, 1831 Walters Dr, Morristown, TN 37814, USA")[:2] == (36.2259489,
                                                                                                       -83.3119401)
    assert T.parse_point("35.1,-85.3 12") is None          # a third number with no words is not an address
    assert T.parse_point("35.1 -85.3 Main St") is None     # with no comma the pair is not taken from a longer text
    # out of range: no point, and the reason (never 35°60' read as 36°)
    assert T.read_point("35°60'00\" N, 86°00'00\" W") == (None, "the Location's minutes or seconds are 60 or more")
    assert T.read_point("35°30'60\" N, 86°00'00\" W") == (None, "the Location's minutes or seconds are 60 or more")
    assert T.read_point("95°30'00\" N, 86°00'00\" W") == (None, "the Location's degrees are out of range")
    assert T.read_point("36.5,-186.4") == (None, "the Location's degrees are out of range")
    assert T.read_point("86°00'00\" W, 35°30'00\" N")[1].endswith("not latitude then longitude")
    assert T.read_point("Portland, TN") == (None, "the Location is not a pair of coordinates")
    assert T.read_point(None) == (None, "no Location given")
    # a slip is refused as a source point, never fixed: a dropped minus, swapped axes, zeros, another state
    assert T.point_problem(36.5, 86.4) == "the point lies outside Tennessee"
    assert T.point_problem(-86.4, 36.5) == "the point lies outside Tennessee"
    assert T.point_problem(0.0, 0.0) == "the point is zero"
    assert T.point_problem(33.75, -84.39) == "the point lies outside Tennessee"          # Atlanta
    assert T.point_problem(36.16, -86.78) is None
    # inside the state's box but outside its boundary (the counties' Census outlines)
    assert T.point_problem(35.2, -82.0) == "the point lies outside Tennessee"            # North Carolina
    assert T.point_problem(36.7, -87.0) == "the point lies outside Tennessee"            # Kentucky
    assert T.point_problem(34.95, -88.5) == "the point lies outside Tennessee"           # Mississippi
    assert T.tn_county(35.1055, -85.3595) == "Hamilton County" and T.tn_county(35.2, -82.0) is None
    # the parsed event carries the reason
    bad = T.parse_lines(lines(V1.replace("36.142875,-86.9144487", "35.2,-82.0")))["events"][0]
    assert bad["point_problem"] == "the point lies outside Tennessee"
    bad = T.parse_lines(lines(V1.replace("36.142875,-86.9144487", "35°60'00\" N, 86°00'00\" W")))["events"][0]
    assert bad["lat"] is None and bad["point_problem"] == "the Location's minutes or seconds are 60 or more"


def test_clock_times():
    assert T.clock("01:30 pm") == "13:30" and T.clock("12:00 am") == "00:00" and T.clock("12:30 PM") == "12:30"
    assert T.clock("7 am") == "07:00" and T.clock("13:30") == "13:30"
    assert T.clock("25:00") is None and T.clock("13:30 pm") is None and T.clock("noon") is None


def _zip(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_a_zip_is_opened_only_on_disk_and_for_its_one_form_pdf():
    form = b"%PDF-1.7 form"
    assert T.form_bytes(form) == (form, None)
    z = _zip({"HQR-CFKZ-94RN8-v1.pdf": form, "photo-v1.jpg": b"\xff\xd8"})
    # opened only when asked (a file already on disk); never by default
    assert T.form_bytes(z) == (None, "a ZIP (not opened)")
    assert T.parse_document(z) == {"read": "a ZIP (not opened)", "events": []}
    assert T.form_bytes(z, allow_zip=True) == (form, None)
    assert T.form_bytes(_zip({"HP5-SKGT-XN7F5-v2.pdf": form}), allow_zip=True) == (form, None)   # a 2021 id
    assert T.form_bytes(_zip({"photo-v1.jpg": b"\xff\xd8"}), allow_zip=True)[1] == "a ZIP with 0 form PDFs"
    assert T.form_bytes(b"<html>403 Forbidden</html>")[1] == "not a PDF or a ZIP"


def rec(permit, day, street, label, vol, sid=None, zone="-06:00"):
    return {"source_record_id": sid or f"{permit.lower()}-{day.replace('-', '')}-{re.sub(r'[^a-z]+', '-', street.lower())}",
            "npdes_permit": permit if permit.startswith("TN") else None, "started_at": f"{day}T00:00:00{zone}",
            "volume_gal": vol, "raw": {"_source_type": label, "row": {"event_address": street, "permit_no": permit},
                                      **({} if permit.startswith("TN") else {"state_permit": permit})}}


def ev(permit, day, street, label, vol, doc, k=1, submitted="2026-11-09"):
    return {"permit": permit, "began_date": day, "street": street, "type_as_written": label, "volume_gal": vol,
            "doc_id": doc, "k": k, "submitted": submitted}


def test_rows_and_form_events_are_tied_one_each_way():
    rows = [rec("TN0099901", "2026-11-04", " 105 Drakewood Dr", "SSO, Wet Weather", 1200),
            rec("TN0099901", "2026-11-04", "101 Fawn Ct", "SSO, Wet Weather", 9000),
            rec("TN0099901", "2026-11-05", "101 Fawn Ct", "SSO, Wet Weather", 50),
            rec("SOP-88068", "2026-11-04", "771 Edmonson Pike", "Release [Sewer], Dry Weather", 200)]
    events = [ev("TN0099901", "2026-11-04", "105 Drakewood Drive", "SSO, Wet Weather", 1200, "A"),
              ev("TN0099901", "2026-11-04", "101 Fawn Ct", "SSO, Dry Weather", 9000, "A", 2),
              ev("TN0099901", "2026-11-04", "99 Fawn Ct", "SSO, Wet Weather", 9000, "B"),      # another house
              ev("SOP-88068", "2026-11-04", "771 Edmonson Pike", "Release [Sewer], Dry Weather", 200, "C")]
    m = T.match_events(rows, events)
    got = {(r["source_record_id"], e["doc_id"], e["k"]) for r, e, _ in m["pairs"]}
    assert got == {(rows[0]["source_record_id"], "A", 1), (rows[1]["source_record_id"], "A", 2),
                   (rows[3]["source_record_id"], "C", 1)}
    basis = {r["source_record_id"]: b for r, _, b in m["pairs"]}
    assert basis[rows[0]["source_record_id"]] == "permit, start day, street, type, volume"
    assert basis[rows[1]["source_record_id"]] == "permit, start day, street, volume"   # TDEC's type changed since
    assert [r["source_record_id"] for r in m["records_unmatched"]] == [rows[2]["source_record_id"]]
    assert [(e["doc_id"], e["k"]) for e in m["events_unmatched"]] == [("B", 1)]
    # a row of another permit or day never takes the event
    assert T.match_events([rec("TN0099999", "2026-11-04", "101 Fawn Ct", "SSO, Wet Weather", 9000)],
                          events[1:2])["pairs"] == []


def test_a_resubmission_is_one_event_and_the_later_filing_is_kept():
    rows = [rec("TN0099901", "2026-11-04", "101 Fawn Ct", "SSO, Wet Weather", 9000)]
    first = ev("TN0099901", "2026-11-04", "101 Fawn Ct", "SSO, Wet Weather", 9000, "OLD", submitted="2026-11-05")
    second = ev("TN0099901", "2026-11-04", "101 Fawn Ct", "SSO, Wet Weather", 9000, "NEW", submitted="2026-11-09")
    m = T.match_events(rows, [first, second])
    assert [e["doc_id"] for _, e, _ in m["pairs"]] == ["NEW"]
    assert [(e["doc_id"], e["replaced_by"]) for e in m["replaced"]] == [("OLD", "NEW")]
    assert m["ambiguous"] == [] and m["events_unmatched"] == []


def test_tdecs_repeats_pair_by_volume_and_a_tie_is_left_ambiguous():
    # two manholes on one street and day: TDEC's table has two rows (id~2), the form two events (one document)
    rows = [rec("TN0099901", "2026-11-05", "115 Demase St", "SSO, Dry Weather", 3000, sid="x-demase"),
            rec("TN0099901", "2026-11-05", "115 Demase St", "SSO, Dry Weather", 1200, sid="x-demase~2")]
    events = [ev("TN0099901", "2026-11-05", "115 Demase St", "SSO, Dry Weather", 1200, "A", 3),
              ev("TN0099901", "2026-11-05", "115 Demase St", "SSO, Dry Weather", 3000, "A", 2)]
    m = T.match_events(rows, events)
    assert {(r["source_record_id"], e["k"]) for r, e, _ in m["pairs"]} == {("x-demase", 2), ("x-demase~2", 3)}
    # the same with no volumes (or equal ones): nothing tells which event is which row's, so neither is matched
    for vols in ((None, None, None, None), (93000, 93000, 93000, 93000)):
        for x, v in zip(rows + events, vols):
            x["volume_gal"] = v
        m = T.match_events(rows, events)
        assert m["pairs"] == [] and len(m["ambiguous"]) == 1
        assert m["ambiguous"][0]["records"] == ["x-demase", "x-demase~2"]
        assert m["ambiguous"][0]["why"] == "2 rows and 2 form events score alike"
        assert m["records_unmatched"] == [] and m["events_unmatched"] == []
    # one row and two identical events of one document: which one is not known
    m = T.match_events(rows[:1], events)
    assert m["pairs"] == [] and m["ambiguous"][0]["why"] == "1 rows and 2 form events score alike"
    assert m["records_unmatched"] == [] and m["events_unmatched"] == []


def test_a_table_row_keeps_the_forms_point_and_only_a_point_in_tennessee():
    waters = []
    e = {"lat": 36.57616567766686, "lon": -86.47758313872636, "water_as_given": "Summers Branch (TN05130206024_0150)",
         "began_date": "2026-11-04", "began_time": "13:30", "ended_date": "2026-11-04", "ended_time": "15:30",
         "reached_water": True, "doc_id": "{326dfcae-e68e-4853-b3bd-c06c4071d717}", "k": 3, "n": 6}
    # decision 57: the operator's point as the form gives it (the table held three decimals before 2026-12-07)
    assert T.table_entry(e, waters) == [36.57616567766686, -86.47758313872636, 0, "13:30", "15:30", 1,
                                        "326DFCAE-E68E-4853-B3BD-C06C4071D717", 3, 6]
    assert waters == ["Summers Branch (TN05130206024_0150)"]
    e2 = {**e, "lat": 36.5, "lon": 86.4, "ended_date": "2026-11-05", "reached_water": None}
    assert T.table_entry(e2, waters)[:6] == [None, None, 0, "13:30", "2026-11-05T15:30", None]
    assert T.record_key("tn0099901-20261104-x") == hashlib.sha1(b"tn0099901-20261104-x").hexdigest()[:12]


def joined(row, waters, **over):
    r = {"source_record_id": "k", "started_at": "2026-11-04T00:00:00-06:00", "ended_at": "2026-11-05T00:00:00-06:00",
         "status": "ended", "lat": None, "lon": None, "coord_source": None, "waterbody_text": None,
         "time_precision": "day",
         "raw": {"time_zone": "America/Chicago", "_placement": "named_water_only",
                 "_water": {"why_none": "the source names no receiving water"}, "row": {"event_address": "x"}}}
    r.update(over)
    T.apply_entry(r, row, waters)
    return r


def test_the_reader_adds_the_operators_point_water_times_and_answer():
    waters = ["Misc tribs to West Fork Drakes Creek from Kentucky stateline to headwaters (TN05110002008_0999)"]
    r = joined([36.576, -86.478, 0, "13:30", "15:30", 1, "326DFCAE-E68E-4853-B3BD-C06C4071D717", 1, 6], waters)
    assert (r["lat"], r["lon"], r["coord_source"], r["coord_precision_m"]) == (36.576, -86.478, "source", None)
    op = r["raw"]["_place_from_operator_coords"]
    assert op["place_tier"] == 1 and op["place_method"] == "operator_coordinates" and op["place_basis"] == T.POINT_BASIS
    assert r["waterbody_text"] == "Misc tribs to West Fork Drakes Creek"
    assert r["raw"]["_water_text_as_given"] == waters[0] and r["raw"]["tdec_segment_id"] == "TN05110002008_0999"
    assert "_water" not in r["raw"]
    assert r["started_at"] == "2026-11-04T13:30:00-06:00" and r["ended_at"] == "2026-11-04T15:30:00-06:00"
    assert r["time_precision"] == "minute" and r["raw"]["ended_at_precision"] == "minute"
    assert r["raw"]["_started_day_as_given"] == "2026-11-04T00:00:00-06:00"
    assert r["raw"]["_ended_as_given_by_table"] == "2026-11-05T00:00:00-06:00"
    assert r["raw"]["reached_water"] is True and "Yes" in r["raw"]["_reached_water_basis"]
    cor = r["raw"]["copy_of_record"]
    assert cor["document_id"] == "326DFCAE-E68E-4853-B3BD-C06C4071D717" and cor["event"] == "1 of 6"
    assert cor["url"] == "https://tdec.tn.gov/docview_api/publicDoc/download/{326DFCAE-E68E-4853-B3BD-C06C4071D717}"
    assert r["raw"]["_placement"] == "named_water_only"          # never the plant: the point or the named water


def test_a_refused_point_keeps_its_words_and_a_point_in_another_county_is_reported_not_refused():
    waters = []
    e = {"lat": 35.2, "lon": -82.0, "location_as_written": "35.2,-82.0", "began_date": "2026-11-04", "doc_id": "D",
         "k": 1, "n": 1, "reached_water": True}
    row = T.table_entry(e, waters)
    assert row[:2] == [None, None] and row[9] == {"as_written": "35.2,-82.0", "why": "the point lies outside Tennessee"}
    e = {**e, "lat": None, "lon": None, "location_as_written": "35°60'00\" N, 86°00'00\" W",
         "point_problem": "the Location's minutes or seconds are 60 or more"}
    assert T.table_entry(e, waters)[9]["why"] == "the Location's minutes or seconds are 60 or more"
    r = joined(T.table_entry(e, waters), waters)
    assert r["lat"] is None and r["coord_source"] is None and "_place_from_operator_coords" not in r["raw"]
    assert r["raw"]["_location_as_written"] == "35°60'00\" N, 86°00'00\" W"
    assert r["raw"]["_place_coords_rejected"] == "the Location's minutes or seconds are 60 or more"
    # a point in Tennessee but another county than TDEC's row: kept, with a note
    r = joined([35.106, -85.36, None, None, None, 1, "D", 1, 1], [],
               raw={"time_zone": "America/New_York", "row": {}, "county": "Marion County"})
    assert r["lat"] == 35.106 and r["raw"]["_point_county_note"] == (
        "the operator's point lies in Hamilton County; TDEC's row gives Marion County")
    r = joined([35.106, -85.36, None, None, None, 1, "D", 1, 1], [],
               raw={"time_zone": "America/New_York", "row": {}, "county": "Hamilton County"})
    assert "_point_county_note" not in r["raw"]


def test_eastern_counties_keep_their_zone_and_a_bad_end_is_not_used():
    r = joined([35.987, -83.858, None, "06:00", "05:00", 1, "D", 1, 1], [],
               started_at="2026-02-26T00:00:00-05:00", ended_at=None, status="unknown",
               raw={"time_zone": "America/New_York", "row": {}})
    assert r["started_at"] == "2026-02-26T06:00:00-05:00"
    assert r["ended_at"] is None and r["status"] == "unknown"                     # an end before the start
    r = joined([35.987, -83.858, None, "22:00", "2026-02-27T01:30", 1, "D", 1, 1], [],
               started_at="2026-02-26T00:00:00-05:00", raw={"time_zone": "America/New_York", "row": {}})
    assert r["ended_at"] == "2026-02-27T01:30:00-05:00"


def test_a_form_that_says_no_water_was_reached_is_placed_as_such_and_a_release_that_says_yes_is_shown():
    r = joined([35.237, -87.371, None, "09:00", "10:30", 0, "D", 1, 1], [])
    assert r["raw"]["reached_water"] is False and r["waterbody_text"] is None
    assert r["raw"]["_no_water_reason"].startswith("the operator's report to TDEC answers")
    rel = joined([35.237, -87.371, 0, "09:00", "10:30", 1, "D", 1, 1], ["Shoal Creek (TN06020001087_1000)"],
                 raw={"time_zone": "America/Chicago", "row": {}, "reached_water": False,
                      "_no_water_reason": "TDEC's Release definition"})
    assert rel["raw"]["reached_water"] is True and "_no_water_reason" not in rel["raw"]
    assert rel["raw"]["_type_said_no_water"] == "TDEC's Release definition" and rel["waterbody_text"] == "Shoal Creek"
    # a version 1 form that does not ask: TDEC's own type decides, as before
    old = joined([35.1, -85.3, None, None, None, None, "D", 1, 1], [],
                 raw={"time_zone": "America/Chicago", "row": {}, "reached_water": False})
    assert old["raw"]["reached_water"] is False and old["time_precision"] == "day"


def test_the_post_hook_joins_the_table_through_the_events_block(monkeypatch, tmp_path):
    _, block = R.load_source("tn-tdec-events-report")
    assert "ingest.tn_transforms.tn_tdec_sewerof" in R.F.listify(block.get("post"))
    rows = csv_json.parse(block, (FIX / "tn_tdec_events.csv").read_bytes())
    plain, _ = R.build("tn-tdec-events-report", block, rows, FETCHED, (), None)
    sid = next(r["source_record_id"] for r in plain if r["source_record_id"].endswith("~2"))
    table = {"format": T.TABLE_FORMAT, "waters": ["Third Creek from Fort Loudoun Reservoir to headwaters "
                                                  "(TN06010201021_1000)"],
             "rows": {T.record_key(sid): [35.961, -83.948, 0, "10:00", "11:15", 1, "D0C", 2, 2]}}
    path = tmp_path / "tn-tdec-sewerof.json"
    path.write_text(json.dumps(table))
    monkeypatch.setattr(T, "TABLE", path)
    T.load_table.cache_clear()
    try:
        recs, stats = R.build("tn-tdec-events-report", block, rows, FETCHED, (), None)
    finally:
        T.load_table.cache_clear()
    assert stats["duplicates"]["sewerof_joined"] == 1 and stats["with_coordinates"] == 1
    assert stats["duplicates"]["sewerof_point_in_other_county"] == 0 and stats["duplicates"]["sewerof_points_refused"] == 0
    r = next(x for x in recs if x["source_record_id"] == sid)
    assert r["lat"] == 35.961 and r["waterbody_text"] == "Third Creek" and r["volume_gal"] == 400
    assert r["started_at"] == "2026-09-15T10:00:00-04:00"                      # Knox County: Eastern
    assert r["raw"]["row"]["event_address"] == "1234 Example Ln"                # TDEC's words as written
    others = [x for x in recs if x["source_record_id"] != sid]
    assert all(x["lat"] is None and x["waterbody_text"] is None for x in others)


def test_the_status_build_places_a_joined_row_by_its_named_water_and_never_by_the_point_alone(monkeypatch):
    from build import status as S
    monkeypatch.setattr(S, "_STATES", set(S.states()) | {"TN"})
    res = S.Resolver(copy.deepcopy(json.loads((FIX / "tn_same_named_waters.json").read_text())), [],
                     placement_rules={})
    base = {"event_id": "tn-tdec-events-report:x", "source_id": "tn-tdec-events-report", "event_type": "sso",
            "npdes_permit": "TN0023582", "water_slugs": [], "water_match": "none"}
    named = joined([35.961, -83.948, 0, "10:00", "11:15", 1, "D", 1, 1],
                   ["Third Creek from Fort Loudoun Reservoir to headwaters (TN06010201021_1000)"], **base)
    named["raw"].update(state="TN", county="Knox County")
    pl = res.resolve(named)
    assert pl["water_slugs"] == ["third-creek-tn"] and pl["water_match"] == "name"
    # a creek we hold no record of: listed, not moved to another water by the point
    lost = joined([35.961, -83.948, 0, "10:00", "11:15", 1, "D", 1, 1],
                  ["Example Branch from Third Creek to headwaters (TN06010201999_0100)"], **base)
    lost["raw"].update(state="TN", county="Knox County")
    pl = res.resolve(lost)
    assert pl["water_slugs"] == [] and pl.get("unplaced_reason")
    # the form says no water was reached: kept, no water, no colour
    dry = joined([35.961, -83.948, None, "10:00", "11:15", 0, "D", 1, 1], [], **base)
    dry["raw"].update(state="TN", county="Knox County")
    pl = res.resolve(dry)
    assert pl["water_slugs"] == [] and pl["no_receiving_water"] == dry["raw"]["_no_water_reason"]


def test_the_committed_table_is_small_and_holds_no_address():
    doc = json.loads(T.TABLE.read_text())
    assert doc["format"] == T.TABLE_FORMAT and T.TABLE.stat().st_size < 3_000_000
    assert doc["counts"]["rows_matched"] == len(doc["rows"]) > 0
    for key, row in doc["rows"].items():
        assert re.fullmatch(r"[0-9a-f]{12}", key) and len(row) in (9, 10)
        lat, lon, widx, start, end, reached, doc_id, k, n = row[:9]
        if len(row) == 10:                                  # the Location as written and why no point was used
            assert lat is None and set(row[9]) == {"as_written", "why"}
        assert lat is None or T.point_problem(lat, lon) is None     # the form's precision (three decimals before a rebuild)
        assert widx is None or 0 <= widx < len(doc["waters"])
        assert start is None or re.fullmatch(r"\d{2}:\d{2}", start)
        assert end is None or re.fullmatch(r"(\d{4}-\d{2}-\d{2}T)?\d{2}:\d{2}", end)
        assert reached in (0, 1, None) and re.fullmatch(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}", doc_id)
        assert 1 <= k <= n
    text = T.TABLE.read_text()
    assert not re.search(r"\b\d{2,5} [A-Z][a-z]+ (St|Rd|Dr|Ave|Ln|Ct)\b", text)   # no street address
    assert "@" not in text and "Users" not in text


# ---------------------------------------------------------------- the table builder (scripts/tn_tdec_sewerof.py)

FAKE_FETCHER = r'''
import json, sys
canned = json.load(open(CANNED))
log = open(LOG, "a")
url, out = sys.argv[1], sys.argv[2]
args = sys.argv[3:]
cap = int(args[args.index("--max-bytes") + 1])
assert args[args.index("--only") + 1] == "isp"
if "--post" in args:
    body = json.load(open(args[args.index("--post") + 1]))
    key = "search:" + body["criteria"]["DocDate"]
else:
    key = "doc:" + url.rsplit("/", 1)[1].strip("{}")
log.write(key + "\n")
log.flush()
ans = canned.get(key)
if isinstance(ans, list) and ans and ans[0] == "403-then":   # a refused exit, then an answer
    seen = open(LOG).read().count(key + "\n")
    ans = None if seen == 1 else ans[1]
if ans is None:
    open(out, "wb").write(b"<html>403</html>"[:118]); print("isp 403 text/html 16 bytes"); sys.exit(0)
data = (json.dumps(ans) if not isinstance(ans, str) else ans).encode()
if len(data) > cap:
    print(f"failed: isp 200: answer larger than {cap} bytes, cut off and not saved"); sys.exit(1)
open(out, "wb").write(data)
print(f"isp 200 application/octet-stream {len(data)} bytes")
'''


def _script():
    import importlib.util
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("tn_tdec_sewerof_script", root / "scripts" / "tn_tdec_sewerof.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _backfill(monkeypatch, tmp_path, canned, records, *extra, split_at=3):
    S = _script()

    class December2026(S.datetime):
        """The script's clock: its month searches run to today's month, and these tests' months end in 2026-12."""

        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 15, 12, 0, tzinfo=tz)

    monkeypatch.setattr(S, "datetime", December2026)
    monkeypatch.setattr(S, "PAUSE_S", 0)
    monkeypatch.setattr(S, "RETRY_PAUSE_S", 0)
    monkeypatch.setattr(S, "SPLIT_AT", split_at)             # a full answer is asked again by ten-day prefix
    (tmp_path / "canned.json").write_text(json.dumps(canned))
    fetcher = tmp_path / "fetcher.py"
    fetcher.write_text(f"CANNED = {str(tmp_path / 'canned.json')!r}\nLOG = {str(tmp_path / 'log.txt')!r}\n"
                       + FAKE_FETCHER)
    (tmp_path / "log.txt").touch()
    events = tmp_path / "events.json"
    events.write_text(json.dumps({"records": records}))
    out = tmp_path / "table.json"
    monkeypatch.setattr(T, "parse_document",
                        lambda content, allow_zip=False: {**T.parse_lines(T.clean_lines(content.decode()[10:])),
                                                          "read": True, "from_zip": False}
                        if content.startswith(b"%PDF-fake") else {"read": "no event block found", "events": []})
    args = ["--fetcher", str(fetcher), "--events", str(events), "--state", str(tmp_path / "state"), "--out", str(out),
            *extra]
    return S, args, out


def _state(tmp_path):
    return json.loads((tmp_path / "state" / "state.json").read_text())


def _log(tmp_path):
    return (tmp_path / "log.txt").read_text().split()


PDF = "application/pdf"


def _row(gid, dd, title="x.pdf", mime=PDF, size=None, permit="TN0099901"):
    r = {"Id": "{" + gid + "}", "PermitNumber": permit, "DocDate": dd, "DocumentTitle": title, "MimeType": mime}
    if size is not None:
        r["ContentSize"] = str(size)
    return r


RECORDS = [rec("TN0099901", "2026-11-04", " 105 Drakewood Dr", "SSO, Wet Weather", 1200, sid="r-drakewood"),
           rec("TN0099901", "2026-11-04", "101 Fawn Ct", "Release [Sewer], Dry Weather", 9000, sid="r-fawn"),
           rec("TN0099901", "2026-11-08", "1 Other St", "SSO, Wet Weather", 10, sid="r-other")]
FORM = "%PDF-fake\n" + V2


def test_the_backfill_searches_skips_zips_caps_answers_resumes_and_writes_the_table(monkeypatch, tmp_path):
    month = [_row("AAAAAAAA-0000-0000-0000-000000000001", "20261109"), _row("B", "20261110", "y.zip", None),
             _row("C", "20261111")]
    canned = {"search:202611": month, "search:2026110": [month[0]],
              "search:2026111": ["403-then", month[1:]], "search:2026112": [], "search:2026113": [],
              "search:202612": [], "doc:AAAAAAAA-0000-0000-0000-000000000001": FORM,
              "doc:C": "%PDF-" + "x" * 9000}
    S, args, out = _backfill(monkeypatch, tmp_path, canned, RECORDS, "--max-doc-bytes", "8000")
    assert S.main(args) == 0
    doc = json.loads(out.read_text())
    assert doc["format"] == T.TABLE_FORMAT and doc["counts"]["rows_matched"] == 2
    assert set(doc["rows"]) == {T.record_key("r-drakewood"), T.record_key("r-fawn")}
    assert doc["rows"][T.record_key("r-fawn")][5] == 0 and doc["rows"][T.record_key("r-drakewood")][2] == 0
    state = _state(tmp_path)
    docs = state["docs"]
    assert docs["B"]["status"] == "not read" and docs["B"]["why"] == "a ZIP by its title or type (not read)"
    assert docs["C"]["status"] == "not read" and docs["C"]["why"] == "larger than 8000 bytes (not read)"
    assert docs["AAAAAAAA-0000-0000-0000-000000000001"]["status"] == "parsed"
    log = _log(tmp_path)
    assert "doc:B" not in log                                  # a ZIP title is never requested
    assert log.count("search:2026111") == 2                    # a refused exit, then another
    assert state["bytes"]["total"] > 0 and state["searches"]["202612"]["n"] == 0
    # the search asks for each document's title, size and type
    assert {"DocumentTitle", "ContentSize", "MimeType"} <= set(S.SEARCH_FIELDS)
    # a second run reads nothing again and keeps the table
    before = len(log)
    assert S.main(args) == 0
    log = _log(tmp_path)
    assert not any(x.startswith("doc:") for x in log[before:])
    assert json.loads(out.read_text())["rows"] == doc["rows"]


def test_the_backfill_never_requests_or_opens_a_zip(monkeypatch, tmp_path):
    month = [_row("Z1", "20261109", "TN0099901-Individual-20261109-x.pdf", "application/x-zip-compressed"),
             _row("Z2", "20261109", "Sewer OF-TN0099901-Individual-20261109-x", None),    # no type, no .pdf
             _row("Z3", "20261109", "old title", "application/octet-stream"),
             _row("Z4", "20261109", "big.pdf", PDF, size=9_000_000),
             _row("Z5", "20261109", "looks.pdf", PDF)]                                   # answers a ZIP's bytes
    canned = {"search:202611": month, "search:202612": [], "doc:Z5": "PK\u0003\u0004 a zip"}
    S, args, out = _backfill(monkeypatch, tmp_path, canned, RECORDS, split_at=200)
    opened = []
    monkeypatch.setattr(T, "form_bytes", lambda *a, **k: opened.append(a) or (None, "x"))
    assert S.main(args) == 0
    docs = _state(tmp_path)["docs"]
    assert docs["Z1"]["why"] == "a ZIP by its title or type (not read)"
    assert docs["Z2"]["why"] == "no type given and no .pdf title (not read)"
    assert docs["Z3"]["why"] == "type application/octet-stream (not read)"
    assert docs["Z4"]["why"] == "larger than 1500000 bytes by its listed size (not read)"
    assert docs["Z5"]["why"] == "a ZIP by the answer's type or first bytes (discarded)"
    assert [x for x in _log(tmp_path) if x.startswith("doc:")] == ["doc:Z5"] and opened == []


def test_a_form_is_matched_under_its_own_permit_never_the_indexs(monkeypatch, tmp_path):
    # TDEC's index lists the document under TN0000001; the form itself says TN0099901
    month = [_row("AAAAAAAA-0000-0000-0000-000000000002", "20261109", permit="TN0000001")]
    canned = {"search:202611": month, "search:202612": [], "doc:AAAAAAAA-0000-0000-0000-000000000002": FORM}
    other = [rec("TN0000001", "2026-11-04", " 105 Drakewood Dr", "SSO, Wet Weather", 1200, sid="r-index-permit")]
    S, args, out = _backfill(monkeypatch, tmp_path, canned, RECORDS[:1] + other)
    assert S.main(args) == 0
    d = _state(tmp_path)["docs"]["AAAAAAAA-0000-0000-0000-000000000002"]
    assert d["permit"] == "TN0099901" and d["permit_in_index"] == "TN0000001"
    rows = json.loads(out.read_text())["rows"]
    assert set(rows) == {T.record_key("r-drakewood")}         # never the index permit's row


def test_the_run_byte_budget_is_hard(monkeypatch, tmp_path):
    canned = {"search:202611": [_row("A", "20261109")], "search:202612": [], "doc:A": FORM}
    # 100 bytes: not even one request fits; the run stops before going over and still writes the table
    S, args, out = _backfill(monkeypatch, tmp_path, canned, RECORDS, "--max-bytes", "100")
    assert S.main(args) == 0
    assert _log(tmp_path) == [] and _state(tmp_path)["bytes"]["total"] == 0 and out.exists()
    # room for the first search only: the next request (here December's) is not made, and the total stays under
    tmp2 = tmp_path / "b"
    tmp2.mkdir()
    S, args, out = _backfill(monkeypatch, tmp2, canned, RECORDS, "--max-bytes", "3500")
    assert S.main(args) == 0
    assert _log(tmp2) == ["search:202612"] and 0 < _state(tmp2)["bytes"]["total"] <= 3500
    # an answer's cap is the smaller of the per-answer cap and what is left
    f = S.Fetcher("x", "isp", S.State(tmp_path / "c"), 1_500_000, 10_000)
    assert f.answer_cap(1_500_000) == 10_000 - S.OVERHEAD - 1
    f.run_bytes = 10_000 - S.OVERHEAD - 500
    with pytest.raises(S.BudgetSpent):
        f.answer_cap(1_500_000)


def test_a_refused_month_search_is_left_for_the_next_run_and_the_rest_is_read(monkeypatch, tmp_path, capsys):
    # TDEC answers some proxy exits with a 403; a month refused on every try no longer ends the run
    month = [_row("AAAAAAAA-0000-0000-0000-000000000003", "20261109")]
    canned = {"search:202611": month, "doc:AAAAAAAA-0000-0000-0000-000000000003": FORM}   # 202612: always 403
    S, args, out = _backfill(monkeypatch, tmp_path, canned, RECORDS, split_at=200)
    assert S.main(args) == 0
    state = _state(tmp_path)
    assert "202612" not in state["searches"] and state["searches"]["202611"]["n"] == 1
    assert state["docs"]["AAAAAAAA-0000-0000-0000-000000000003"]["status"] == "parsed"
    assert json.loads(out.read_text())["counts"]["rows_matched"] == 2
    # the next run asks the refused month again
    canned["search:202612"] = []
    (tmp_path / "canned.json").write_text(json.dumps(canned))
    assert S.main(args) == 0
    assert _state(tmp_path)["searches"]["202612"]["n"] == 0
    # a run that is refused month after month stops, as a refused tier
    monkeypatch.setattr(S, "MAX_REFUSED_MONTHS", 1)
    del canned["search:202612"]
    (tmp_path / "canned.json").write_text(json.dumps(canned))
    _st = tmp_path / "state" / "state.json"
    s = json.loads(_st.read_text()); s["searches"].pop("202612"); _st.write_text(json.dumps(s))
    capsys.readouterr()
    assert S.main(args) == 2
    assert '"months_refused": [\n  "202612"\n ]' in capsys.readouterr().out   # the stop names the months it left


def test_a_document_date_is_read_as_yyyymmdd_or_as_mmddyyyy():
    S = _script()
    assert S.doc_date("20221202") == date(2022, 12, 2)
    assert S.doc_date("12022022") == date(2022, 12, 2)        # a few 2022 forms are listed month first
    assert S.doc_date("20221302") is None and S.doc_date("2022-12-02") is None and S.doc_date(None) is None


CORRECTION = """Permit Number
TN0099903
Sewer Overflow Event (1 of 1)
Street: Spring Street
Type of Event
SSO, Wet Weather
CORRECTION REQUEST (CORRECTED)
Please Confirm Dry v.s Wet Weather Event
Please confirm this is a wet weather event.
Created on 7/15/2026 10:14 AM by EXAMPLE STAFF
1 COMMENT
EXAMPLE FILER (filer@example.org) (7/15/2026 11:00 AM)
It rained that morning.
Date Event Began
07/13/2026
Location
36.29193812565276,-82.46484756381018
CORRECTION REQUEST (APPROVED)
Duplicate Lat/long
The points are the same for two structures.
Created on 7/16/2026 9:00 AM by EXAMPLE STAFF
Name of Receiving Water
Browns Creek
"""


def test_a_correction_request_is_tdecs_note_and_never_the_filers_answer():
    e = T.parse_lines(lines(CORRECTION))["events"][0]
    assert e["type_as_written"] == "SSO, Wet Weather" and e["began_date"] == "2026-07-13"
    assert (e["lat"], e["lon"]) == (36.29193812565276, -82.46484756381018) and e["water_name"] == "Browns Creek"
    assert e["staff_note"].startswith("Please Confirm Dry v.s Wet Weather Event") and "@" not in json.dumps(e)


def test_an_event_kept_with_a_note_in_its_answers_is_cut_and_its_point_read_again():
    kept = {"type_as_written": "SSO, Dry Weather CORRECTION REQUEST (CORRECTED) SSO or release Created on 12/19/2025 "
                               "9:33 AM by EXAMPLE STAFF",
            "location_as_written": "35.14296893418594,-85.05570290793456 CORRECTION REQUEST (CORRECTED) Duplicate "
                                   "Lat/long Thanks, EXAMPLE STAFF someone@example.org Created on 6/30/2025 1:09 PM",
            "lat": None, "lon": None, "point_problem": "the Location is not a pair of coordinates", "k": 1}
    e = T.without_staff_notes(kept)
    assert e["type_as_written"] == "SSO, Dry Weather" and e["location_as_written"] == "35.14296893418594,-85.05570290793456"
    assert (e["lat"], e["lon"]) == (35.14296893418594, -85.05570290793456) and e["k"] == 1
    assert T.without_staff_notes({"type_as_written": "SSO, Wet Weather", "lat": 1.0}) == {"type_as_written": "SSO, Wet Weather", "lat": 1.0}
    assert kept["lat"] is None                                 # the kept event is left as it was


TWO_NOTES = """Permit Number
TN0099903
Sewer Overflow Event (1 of 1)
Street: Spring Street
Name of Receiving Water
Browns Creek
NOTE (CREATED)
Name of Receiving Water
The name is Browns Creek.
Created on 7/15/2026 10:14 AM by EXAMPLE STAFF
CORRECTION REQUEST (CORRECTED)
Name of Receiving Water
Please confirm the receiving water.
Created on 7/16/2026 9:00 AM by EXAMPLE STAFF
1 COMMENT
EXAMPLE FILER (filer@example.org) (7/16/2026 11:00 AM)
Confirmed, Browns Creek.
Est. Volume (Gallons)
4,600
"""


def test_a_second_note_on_a_field_is_the_staffs_too_and_its_replies_go_nowhere():
    e = T.parse_lines(lines(TWO_NOTES))["events"][0]
    assert e["water_as_given"] == "Browns Creek" and e["water_name"] == "Browns Creek" and e["volume_gal"] == 4600
    assert e["staff_note"].count("[Name of Receiving Water]") == 2 and "@" not in json.dumps(e)


def test_a_filers_own_words_like_a_note_header_are_never_cut():
    kept = {"type_as_written": "SSO, Wet Weather NOTE (CREATED) by the crew on site", "lat": None}
    assert T.without_staff_notes(kept) == kept


def test_a_saved_event_refused_by_an_earlier_reader_gets_its_point_from_the_same_location():
    saved = {"k": 1, "location_as_written": "35.4535883,-86.78065500000001 401 Woodside Ave, Lewisburg, TN 37091, USA",
             "lat": None, "lon": None, "point_problem": "the Location is not a pair of coordinates"}
    ev = T.with_point_read_again(saved)
    assert (ev["lat"], ev["lon"], ev["point_form"], ev["point_problem"]) == (35.4535883, -86.78065500000001, "decimal",
                                                                            None)
    assert ev["location_as_written"] == saved["location_as_written"]       # the text as the form gives it
    kept = {"k": 2, "location_as_written": "Portland, TN", "lat": None, "lon": None, "point_problem": "x"}
    assert T.with_point_read_again(kept) is kept
    had = {"k": 3, "location_as_written": "36.1,-86.7 Main St", "lat": 36.0, "lon": -86.0}
    assert T.with_point_read_again(had) is had                            # a saved point is never replaced
