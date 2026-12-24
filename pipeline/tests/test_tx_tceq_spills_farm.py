"""TCEQ's emergency response spill records that name manure or other livestock waste (ingest/tx_tceq_spills_farm.py):
farm waste releases. fixtures/tx_tceq_spills_farm/rows.json is cut from the answer of data.texas.gov (2026-12-23) to the
reader's query (1,109 rows, 947 incidents): every row of the 8 incidents kept, of every incident left out as an odour,
a carcass or processing waste, and of every fifteenth incident left out as no livestock waste (106 incidents, 142 rows;
every field of a row as served), with each telephone number and e-mail address replaced by a dummy of the same form
(555-01xx, @example.org).
Run from pipeline/: python -m pytest tests/test_tx_tceq_spills_farm.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as S  # noqa: E402
from ingest import socrata_query as Q  # noqa: E402
from ingest import tx_tceq_spills_farm as T  # noqa: E402
from ingest.echo_pacing import Requests  # noqa: E402
from tests.test_farm_release import RULES  # noqa: E402
from tests.test_status import NOW, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import _ma  # noqa: E402
from tests.test_tx_tceq_complaints_livestock import Answer, serve  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "tx_tceq_spills_farm"
AT = "2026-12-23T16:00:00Z"
D = timedelta(days=1)
ROWS = json.loads((FIX / "rows.json").read_text(encoding="utf-8"))
KEPT = {"404191", "274410", "259323", "257404", "125360", "99816", "26235"}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(Q, "http_get", refuse)
    monkeypatch.setattr(Q.time, "sleep", lambda s: None)


@pytest.fixture(scope="module")
def recs():
    state = {}
    T.fold(state, T.saved_answer(str(FIX / "rows.json")), AT)
    out, left, ids, before = T.records(state, AT)
    return {r["source_record_id"]: r for r in out}, left, ids, state


def rows_of(key: str) -> list[dict]:
    return [r for r in ROWS if r["incid_track_num"] == key]


def one(rows: list[dict], **kw) -> dict | None:
    rs = [{**r, **kw} for r in rows]
    r, _ = T.record(rs[0]["incid_track_num"], {"rows": rs, "first_seen_at": AT, "last_seen_at": AT}, AT)
    return r


def row(**kw) -> list[dict]:
    """One incident of one row, from 404191's row with fields changed (None removes a field, as SODA leaves it out)."""
    base = {**rows_of("404191")[0], **kw}
    return [{k: v for k, v in base.items() if v is not None}]


# ---------------------------------------------------------------- the fixture, whole

def test_the_fixture_reads_whole_with_its_left_out_incidents_counted(recs):
    out, left, ids, state = recs
    assert len(state["incidents"]) == 106 and state["table"]["rows"] == 142
    assert set(out) == KEPT
    assert left == {"carcasses": 5, "not_livestock_waste": 61, "odour_or_air": 31, "processing": 2}
    assert ids["processing"] == ["224475", "306465"]
    assert ids["carcasses"] == ["15692", "21652", "55674", "410284", "466102"]
    for r in out.values():
        assert r["event_type"] == "farm_release" and r["status"] == "unknown" and r["ended_at"] is None
        assert r["time_precision"] == "day"


def test_the_one_release_since_2023_is_tceqs_record_of_the_cottonwood_creek_spill(recs):
    out, _, _, _ = recs
    r = out["404191"]
    assert [k for k, x in out.items() if x["reported_at"] >= "2023"] == ["404191"]
    assert r["farm"]["water_reached"] == "yes" and r["raw"]["reached_water"] is True
    assert r["farm"]["water_reached_words"] == ("Receiving Water Body: Cottonwood Creek. There was an estimated 2000 "
                                                "gallons of the manure "
                                                "entered into Cottonwood Creek")
    assert r["waterbody_text"] == "Cottonwood Creek"
    assert r["farm"]["material_as_written"] == "Manure" and r["farm"]["quantity_as_written"] == "9000 GALLONS"
    assert r["volume_gal"] == 9000 and r["volume_text"] == "9,000 gallons"
    assert r["started_at"] == r["reported_at"] == "2023-06-28T00:00:00-05:00"
    assert r["raw"]["started_basis"] == "incident" and r["raw"]["county"] == "Henderson County"
    # TCEQ's placeholder entity names no operation; the coordinates in the account are not read
    assert "facility_as_written" not in r["farm"] and r["lat"] is None and r["lon"] is None
    assert "903-555-0115" in r["raw"]["account"]


def test_the_seven_records_water_answers(recs):
    out, _, _, _ = recs
    got = {k: (r["farm"]["water_reached"], r["waterbody_text"]) for k, r in out.items()}
    assert got == {"404191": ("yes", "Cottonwood Creek"), "274410": ("not stated", None),
                   "259323": ("not stated", None), "257404": ("yes", "Red Gulley Creek"),
                   "125360": ("yes", "Un-named tributary to the North Bosque River in the Brazos River Basin"),
                   "99816": ("not stated", None), "26235": ("not stated", None)}


def test_the_seven_records_kinds_by_who_speaks(recs):
    # TCEQ's investigators' own findings are its record; a complaint, a private citizen's call and a complaint passed
    # on are complaints; a call whose row does not say who called keeps the incident record
    out, _, _, _ = recs
    got = {k: r["farm"]["record_kind"] for k, r in out.items()}
    assert got == {"404191": "agency_record", "125360": "agency_record", "257404": "agency_record",
                   "259323": "complaint", "26235": "complaint", "274410": "complaint", "99816": "complaint"}
    assert out["404191"]["raw"]["record_kind_basis"].startswith("TCEQ's own words record what its staff saw")
    assert "2000 gallons of the manure entered into Cottonwood Creek" in out["404191"]["raw"]["record_kind_basis"]
    assert out["257404"]["raw"]["record_kind_basis"] == T.KIND_BASIS[None]
    assert out["274410"]["raw"]["record_kind_basis"].startswith("another person's account")


def test_a_receiving_water_on_a_callers_account_makes_no_yes(recs):
    out, _, _, _ = recs
    for k in ("26235", "274410"):
        r = out[k]
        assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
        assert r["waterbody_text"] is None and r["raw"]["receiving_water_as_written"]
        assert r["raw"]["receiving_water_note"] == T.RECEIVING_ON_ACCOUNT
        assert "water_reached_words" not in r["farm"]


@pytest.mark.parametrize("description,comments,action,kind,water", [
    # 1. TCEQ's staff saw it: the agency's record; the row holds a private citizen's call, so the receiving water is
    # that call's, and the investigator saw the discharge reach a ditch only
    ("Ann Example, a private citizen, called about manure in a creek.",
     "The investigator observed manure discharging from the lagoon into the ditch.", None, "agency_record",
     "not stated"),
    ("Ann Example, a private citizen, called about manure in a creek.",
     "The investigator observed manure discharging from the lagoon into Example Creek.", None, "agency_record", "yes"),
    # an investigator's own finding in the description is TCEQ's
    ("Investigators responded to a complaint and noted manure entering Example Creek.", None, None, "agency_record",
     "yes"),
    # another agency's finding is no finding of TCEQ's; a passive done by a neighbour and a complainant's words
    ("Caller reports manure in creek.", "TPWD observed dead fish and a discharge in Example Creek.", None,
     "agency_record", "yes"),
    ("A neighbor called.", "Manure was observed flowing into Example Creek by the neighbor.", None, "complaint",
     "not stated"),
    ("Complainant: manure was observed discharging into the creek.", None, None, "complaint", "not stated"),
    # the party must be the one who reports
    ("The responsible party was contacted about a spill of manure.", None, None, "agency_record", "yes"),
    # 2. the responsible party reports its own spill: the agency's record
    ("The responsible party called to report a spill of manure at the dairy.", None,
     "The Emergency Response oversight has been completed.", "agency_record", "yes"),
    ("The owner of the dairy called to report their own spill of manure.", None, None, "agency_record", "yes"),
    # 3. anyone else's account: a complaint, the receiving water decides nothing
    ("Complaint about neighbor with pigs that has pig manure entering stream when it rains.", None,
     "Referred to the Region Water Section to be handled as a complaint.", "complaint", "not stated"),
    ("Ann Example, a private citizen, called with an initial notification of a spill.", None,
     "The Emergency Response oversight has been completed.", "complaint", "not stated"),
    # the row does not say who called: the incident record stays
    ("Ms. Ann Example called with an initial notification of a spill of manure.", None,
     "The incident information has been referred to the Water Section.", "agency_record", "yes"),
    # a staff finding that finds nothing is no finding
    ("A neighbor called about manure.", "The investigator did not observe any discharge.", None, "complaint",
     "not stated"),
])
def test_who_speaks_decides_the_kind(description, comments, action, kind, water):
    r = one(row(description=description, comments=comments, action=action, rcv_wtr_body_txt="Example Creek"))
    assert (r["farm"]["record_kind"], r["farm"]["water_reached"]) == (kind, water)
    assert r["waterbody_text"] == ("Example Creek" if water == "yes" else None)


def test_a_point_as_given_and_the_operation_as_written(recs):
    out, _, _, _ = recs
    r = out["125360"]
    assert (r["lat"], r["lon"], r["coord_source"]) == (32.15, -98.07, "source")
    assert r["raw"]["point_basis"].startswith("Latitude and Longitude as TCEQ gives them")
    assert r["farm"]["facility_as_written"] == "HILLSIDE DAIRY" and r["farm"]["animal"] == "cattle"
    assert r["waterbody_text"] == "Un-named tributary to the North Bosque River in the Brazos River Basin"
    assert r["started_at"] is None and "started_basis" not in r["raw"]


@pytest.mark.parametrize("lat,lon,kept", [("31.5", "-97.1", True), ("31.5", "97.1", False), ("0", "0", False),
                                          ("x", "-97.1", False), ("45.0", "-97.1", False)])
def test_a_point_outside_texas_is_not_used(lat, lon, kept):
    r = one(row(lat_dec_coord_num=lat, long_dec_coord_num=lon))
    assert (r["lat"] is not None) == kept
    if not kept:
        assert r["lat"] is None and r["lon"] is None and r["coord_source"] is None and r["raw"]["point_basis"]


# ---------------------------------------------------------------- water reached

def test_the_first_receiving_water_that_names_a_water():
    rows = row(rcv_wtr_body_txt="NA", media_name="WASTE", comments=None, action=None)
    rows += [{**rows[0], "rcv_wtr_body_txt": "Bear Creek"}]
    assert one(rows)["waterbody_text"] == "Bear Creek"
    assert one(rows)["raw"]["receiving_water_as_written"] == "NA"


@pytest.mark.parametrize("start,received,s_iso,r_iso,prec", [
    ("2024-07-01T12:34:56.000", "2024-07-01T13:05:00.000", "2024-07-01T12:34:00-05:00", "2024-07-01T13:05:00-05:00",
     "minute"),
    ("2024-07-01T00:00:00.000", "2024-07-02T09:15:00.000", "2024-07-01T00:00:00-05:00", "2024-07-02T09:15:00-05:00",
     "day"),
    ("", "2024-07-02T09:15:00.000", None, "2024-07-02T09:15:00-05:00", "minute"),
    ("2024-01-10T00:00:00.000", "2024-01-10T00:00:00.000", "2024-01-10T00:00:00-06:00", "2024-01-10T00:00:00-06:00",
     "day"),
])
def test_times_at_the_precision_the_table_gives(start, received, s_iso, r_iso, prec):
    r = one(row(start_dt=start or None, rcvd_dt=received))
    assert (r["started_at"], r["reported_at"], r["time_precision"]) == (s_iso, r_iso, prec)


def test_a_start_with_a_time_keeps_it_beside_a_receipt_of_a_day():
    r = one(row(start_dt="2024-07-01T12:34:56.000", rcvd_dt="2024-07-02T00:00:00.000"))
    assert r["time_precision"] == "minute" and r["started_at"] == "2024-07-01T12:34:00-05:00"
    assert r["raw"]["reported_precision"] == "day"


def test_every_county_reads_texas_clock_america_chicago():
    r = one(row(loc_cnty_name="EL PASO"))
    assert r["started_at"] == "2023-06-28T00:00:00-05:00" and r["raw"]["time_zone"] == "America/Chicago"


def test_one_quantity_per_material_row_as_written():
    base = row(material_name="Manure", amt_num="100.00", uom_cd="GALLONS")
    rows = base + [{**base[0], "material_name": "Poultry litter"}, {**base[0], "media_name": "WASTE"}]
    r = one(rows)
    assert r["farm"]["quantity_as_written"] == "100.00 GALLONS; 100.00 GALLONS" and r["volume_gal"] == 200


@pytest.mark.parametrize("amount", ["1e10000", "9" * 40, "-5", "0", "0.00", "NaN", "Infinity", "1,000", ""])
def test_an_amount_that_is_not_a_plain_number_is_no_quantity(amount):
    assert T.number(amount) is None
    r = one(row(amt_num=amount))
    assert "quantity_as_written" not in r["farm"] and r["volume_gal"] is None


def test_a_water_row_dropped_in_a_reread_keeps_its_answer(recs):
    _, _, _, state = recs
    st = copy.deepcopy(state)
    rows = [r for r in ROWS if not (r["incid_track_num"] == "125360" and r["media_name"] == "WATER")]
    T.fold(st, {"count": len(rows), "rows": rows}, "2026-12-24T16:00:00Z")
    r = {x["source_record_id"]: x for x in T.records(st, AT)[0]}["125360"]
    assert r["farm"]["water_reached"] == "yes" and r["raw"]["rows_from_an_earlier_read"]


def test_a_receiving_water_that_names_a_water_is_yes_with_the_field_quoted():
    r = one(row(comments=None, action=None))
    assert r["farm"]["water_reached"] == "yes"
    assert r["farm"]["water_reached_words"] == "Receiving Water Body: Cottonwood Creek"


@pytest.mark.parametrize("media", ["WATER", "WASTE", "AIR", None])
def test_media_decides_nothing_and_stays_in_raw(media):
    r = one(row(media_name=media, rcv_wtr_body_txt="NA", comments=None, action=None))
    assert r["farm"]["water_reached"] == "not stated" and "water_reached_words" not in r["farm"]
    assert r["raw"]["media"] == ([media] if media else [])


@pytest.mark.parametrize("written", ["NA", "None", "None`", "n/a", "", "UNKNOWN", "No water impacted",
                                     "CONTAINED ON SITE", "GROUND", "DRAINAGE DITCH", "Storm Drain", "None reached"])
def test_a_receiving_water_of_no_water_leaves_the_shared_rules(written):
    base = dict(rcv_wtr_body_txt=written or None, action=None)
    r = one(row(**base, comments=None, description="The caller said the manure entered Bear Creek."))
    assert r["farm"]["water_reached"] == "not stated" and "water_reached_words" not in r["farm"]
    r = one(row(**base, comments="An estimated 2000 gallons of manure entered Bear Creek."))
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Bear Creek"
    assert r["farm"]["water_reached_words"] == "An estimated 2000 gallons of manure entered Bear Creek"
    r = one(row(**base, comments="The manure did not reach any surface water."))
    assert r["farm"]["water_reached"] == "no" and r["raw"]["reached_water"] is False
    assert r["raw"]["_no_water_reason"] == "The manure did not reach any surface water"


@pytest.mark.parametrize("written,named", [("Cottonwood Creek", True), ("Segment 1213 of the Brazos River Basin", True),
                                           ("NEIGHBORING STOCK TANK", True), ("Laguna Madre", True),
                                           ("No water impacted", False), ("Storm Drain", False), ("GROUND", False)])
def test_which_receiving_water_values_name_a_water(written, named):
    assert T.names_a_water(written) is named


@pytest.mark.parametrize("media,written,kept", [("WATER", None, False), ("WATER", "NA", False), ("WASTE", "Pine Creek", True),
                                                ("AIR", "Pine Creek", True), ("WASTE", "No water impacted", False)])
def test_land_application_is_kept_only_beside_a_named_receiving_water(media, written, kept):
    r = {"incid_track_num": "1", "description": "The neighbor is spreading manure on a field.", "media_name": media}
    if written:
        r["rcv_wtr_body_txt"] = written
    assert T.farm_class([r])["kept"] is kept


def test_drain_words_stay_beside_a_yes_from_the_receiving_water():
    r = one(row(rcv_wtr_body_txt="Pine Creek", action=None,
                comments="Manure entered the storm drain. The manure did not reach any surface water."))
    assert r["farm"]["water_reached"] == "yes"
    assert r["farm"]["drain_entered_words"] == "Manure entered the storm drain"


def test_a_named_receiving_water_beside_a_denial_stays_yes_and_keeps_the_denial_in_raw():
    r = one(row(action=None, comments="The manure did not reach any surface water."))
    assert r["farm"]["water_reached"] == "yes"
    assert r["farm"]["water_reached_words"] == "Receiving Water Body: Cottonwood Creek"
    assert r["raw"]["_water_words"] == "The manure did not reach any surface water"


@pytest.mark.parametrize("written,name", [("NA", None), ("None", None), ("None`", None), ("n/a", None), ("", None),
                                          ("UNKNOWN", None), ("Cottonwood Creek", "Cottonwood Creek"),
                                          ("Segment 1213 of the Brazos River Basin",
                                           "Segment 1213 of the Brazos River Basin")])
def test_the_receiving_water_as_written(written, name):
    r = one(row(rcv_wtr_body_txt=written or None, media_name="WASTE", comments=None, action=None))
    assert r["waterbody_text"] == name


def test_drain_words_from_tceqs_comment():
    r = one(row(rcv_wtr_body_txt="NA", action=None, comments="Manure entered the storm drain at the intersection."))
    assert r["farm"]["water_reached"] == "not stated"
    assert r["farm"]["drain_entered_words"] == "Manure entered the storm drain at the intersection"


# ---------------------------------------------------------------- which incidents are farm waste

@pytest.mark.parametrize("material,description,comments,kept", [
    ("Manure", "A tractor with a haul tank rolled over.", None, True),
    ("Other", "On July 1, an unknown amount of manure and urine, were spilled at Old Richmond Road.", None, True),
    ("Sewage", "an unknown amount of sewage and horse manure was discharged at Longhorn Drive.", None, True),
    (None, "The owners are dumping chicken manure on the property next to the callers property.", None, True),
    ("Agricultural waste", "The investigators noted the water was running off a field.",
     "The operator discharged waste from the CAFO into the ditch.", True),
    ("Slurry Oil", "The spill occurred from a slurry run down line at the refinery.", None, False),
    ("Zinc", "a spill of 5 gallons of Nickle/Zinc Slurry from a pipe.", None, False),
    ("Silver compounds", "440 gallons of photographic waste was spilled near Dairy Ashford, Houston.", None, False),
    ("UNKNOWN SUBSTANCE", "I asked what was spilled (ie: crude oil? used oil? gasoline? manure?).", None, False),
    ("Diesel fuel", "A truck hauling livestock range cubes overturned spilling diesel on the road.", None, False),
    (None, "Caller stated the neighbors rumored that someone is spreading turkey manure on a field.", None, False),
    (None, "the neighbor is fertilizing with turkey manure and the odors are terrible.", None, False),
    ("ODORS", "Caller complaining that neighbor is spreading manure on adjacent property.", None, False),
    ("Process Water", "Pilgrims Pride reported a spill of poultry process water.", None, False),
    ("Dead Livestock", "decomposing deer carcass next to the river.", None, False),
    ("Other", "an unknown quantity of dairy waste water was spilled.", "The plant manager found it in the ditch.",
     False),
    ("Other", "an unknown quantity of dairy waste water was spilled at a farm.", None, True),
    ("Diesel fuel", "800 gallons of diesel fuel were released at Frontier Feed Yard.", None, False),
    ("Other", "Dairy wastewater spilled from the farm lagoon.", "A nearby processing plant was unaffected.", True),
    ("Waste Beef", "a spill of beef waste on westbound lane of Houston Street.", None, False),
    ("Beef waste", "a spill on Houston Street.", None, False),
    ("Beef waste; Manure", "a spill on Houston Street.", None, True),
    (None, "Cattle waste spilled into Bear Creek.", None, True),
    (None, "Sow waste spilled into Bear Creek.", None, True),
])
def test_farm_class_both_ways(material, description, comments, kept):
    rows = [{k: v for k, v in {"incid_track_num": "1", "material_name": material, "description": description,
                               "comments": comments, "media_name": "WASTE"}.items() if v is not None}]
    assert T.farm_class(rows)["kept"] is kept


def asked(text: str) -> bool:
    """Whether the candidate query would ask for a row whose description is text (its own like forms)."""
    t = text.lower()
    return any(w in t for w in T.CANDIDATE_WORDS) or \
        any(t.startswith(w.lstrip()) for w in T.CANDIDATE_WORDS if w.startswith(" "))


def test_every_word_the_rule_takes_is_one_the_query_asks_for():
    from ingest import ia_dnr_focomp_spills as SH
    from ingest import il_iema_hazmat as IL
    for alt in list(SH._ANIMAL_ALT.values()) + [IL._ANIMAL]:
        for w in alt.split("|"):
            word = w.replace("?", "").replace("\\w*", "").replace("(?:y|ies)", "y")
            rows = [{"incid_track_num": "1", "description": f"{word} manure spilled into Bear Creek.", "media_name": "WASTE"}]
            assert T.farm_class(rows)["kept"] and T.covered([f"{word} manure"])
    # each animal word before a waste word alone, with no other word the query asks for, in every spelling
    for alt in list(SH._ANIMAL_ALT.values()):
        for w in alt.split("|"):
            word = w.replace("?", "").replace("\\w*", "")
            for text in (f"{word} waste spilled into Bear Creek.", f"The {word} waste spilled into Bear Creek.",
                         f"{word}-waste spilled into Bear Creek."):
                rows = [{"incid_track_num": "1", "description": text, "media_name": "WASTE"}]
                c = T.farm_class(rows)
                if c["kept"]:
                    assert T.covered(c["words"]) and asked(text), text
    for text in ("Steer waste spilled into Bear Creek.", "Layer waste spilled into Bear Creek.",
                 "Hen waste spilled into Bear Creek.", "The sow waste ran into the creek."):
        rows = [{"incid_track_num": "1", "description": text, "media_name": "WASTE"}]
        assert T.farm_class(rows)["kept"] and asked(text), text
    for text, kept in (("Hen,waste spilled into Bear Creek.", False), ("Pig waste spilled into Bear Creek.", True),
                       ("Feedlot runoff ran into the creek.", True)):
        rows = [{"incid_track_num": "1", "description": text, "media_name": "WASTE"}]
        assert T.farm_class(rows)["kept"] is kept, text
        assert not T.farm_class(rows)["kept"] or T.covered(T.farm_class(rows)["words"])


def test_land_application_beside_a_water_is_kept():
    rows = [{"incid_track_num": "1", "description": "The neighbor is spreading manure that runs off into the creek.",
             "media_name": "AIR"}]
    assert T.farm_class(rows)["kept"] is True


def test_an_incident_before_2000_is_counted_by_year_and_not_published(recs):
    _, _, _, state = recs
    st = copy.deepcopy(state)
    for r in st["incidents"]["404191"]["rows"]:
        r["start_dt"] = "1999-12-30T00:00:00.000"
    out, _, _, before = T.records(st, AT)
    assert "404191" not in {r["source_record_id"] for r in out} and before == {"1999": 1}


# ---------------------------------------------------------------- saved state and the run

def test_a_short_answer_is_refused_and_a_gone_incident_keeps_its_record(recs):
    _, _, _, state = recs
    st = copy.deepcopy(state)
    with pytest.raises(Q.QueryError, match="short answer"):
        T.fold(st, {"count": 10, "rows": ROWS[:10]}, "2026-12-24T16:00:00Z")
    one_each = list({r["incid_track_num"]: r for r in ROWS}.values())
    with pytest.raises(Q.QueryError, match="rows where the last read held 142"):
        T.fold(st, {"count": len(one_each), "rows": one_each}, "2026-12-24T16:00:00Z")
    renamed = [{("media" if k == "media_name" else k): v for k, v in r.items()} for r in ROWS]
    with pytest.raises(Q.QueryError, match="fills media_name on fewer rows"):
        T.fold(st, {"count": len(renamed), "rows": renamed}, "2026-12-24T16:00:00Z")
    assert st == state
    T.fold(st, {"count": 141, "rows": [r for r in ROWS if r["incid_track_num"] != "404191"]}, "2026-12-24T16:00:00Z")
    out = {r["source_record_id"]: r for r in T.records(st, AT)[0]}
    assert out["404191"]["raw"]["no_longer_listed_since"] == "2026-12-24"


def test_a_run_reads_the_count_and_the_rows_once_a_day(tmp_path, monkeypatch):
    body = (FIX / "rows.json").read_bytes()
    calls = serve(monkeypatch, [Answer(b'[{"n":"142"}]'), Answer(body)])

    def run(at):
        T.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(tmp_path / "o.json"), "--raw-dir",
                str(tmp_path / "raw")])
        return json.loads((tmp_path / "o.json").read_text())
    out = run(AT)
    assert out["ok"] is True and len(out["records"]) == 7 and out["meta"]["requests"] == 2 and len(calls) == 2
    # the public phrases on the Sources page; the reason codes stay on the ids
    assert set(out["meta"]["left_out"]) <= set(T.LEFT_OUT_WORDS.values())
    assert set(out["meta"]["left_out_ids"]) <= set(T.LEFT_OUT_WORDS)
    assert sum(out["meta"]["left_out"].values()) == sum(len(v) for v in out["meta"]["left_out_ids"].values())
    assert calls[0][1]["$where"] == T.WHERE and "lower(material_name) like '%manure%'" in T.WHERE
    out = run("2026-12-24T00:00:00Z")
    assert out["meta"]["requests"] == 0 and len(out["records"]) == 7
    serve(monkeypatch, [Answer(b'[{"n":"143"}]'), Answer(body)])
    out = run("2026-12-24T17:00:00Z")
    assert out["ok"] is False and "short answer" in out["error"] and len(out["records"]) == 7
    monkeypatch.setattr(Q, "PAGE_ROWS", 100)
    serve(monkeypatch, [Answer(b'[{"n":"142"}]'), Answer(json.dumps(ROWS[:100]).encode()),
                        Answer(json.dumps(ROWS[100:]).encode())])
    assert len(T.read_table(Requests(None))["rows"]) == 142


# ---------------------------------------------------------------- the status build

def build(records, monkeypatch):
    monkeypatch.setattr(S, "_RULES", RULES)
    w = world(tmp_events(records))
    w["reaches"] = {}
    return S.build(now=NOW, write=False, state_outlines=_ma(), **w)


def moved(r: dict, **kw) -> dict:
    out = copy.deepcopy(r)
    out["raw"] = {**out["raw"], "state": "MA"}
    out.update(kw)
    return out


def test_status_a_record_that_reached_a_named_water_takes_the_farm_caution(recs, monkeypatch):
    out, _, _, _ = recs
    r = moved(out["404191"], started_at=iso(NOW - 2 * D), reported_at=iso(NOW - 2 * D),
              water_slugs=["other-pond-ma"], water_match="name")
    st, hist = build([r], monkeypatch)
    assert st["waters"]["other-pond-ma"]["status_by_category"]["farm"] == "yellow"


def test_status_a_record_that_says_no_water_was_reached_colours_nothing(monkeypatch):
    r = one(row(rcv_wtr_body_txt="NA", action=None, comments="The manure did not reach any surface water."))
    r = moved(r, started_at=iso(NOW - 2 * D), reported_at=iso(NOW - 2 * D))
    st, _ = build([r], monkeypatch)
    assert st["placements"][r["event_id"]].get("no_receiving_water")


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_step_list_law_and_register_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    y = (root / "data" / "sources" / f"{T.SOURCE_ID}.yaml").read_text()
    assert f'id: "{T.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["TX"]' in y
    assert T.URL in y and "TCEQ organizational unit divided between Air, Waste, and Water" in y
    assert "tx_tceq_spills_farm (TCEQ's emergency response spill records" in (root / "Makefile").read_text()
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert T.SOURCE_ID in law["TX"]["read_by_site"]
    reg = json.loads((root / "data" / "notice-channels" / "tx.json").read_text())["channels"]
    rows = [c for c in reg if T.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in rows] == ["tx-tceq-emergency-response-spills"]
    assert rows[0]["feed_source_id"] == T.SOURCE_ID and "farm waste releases" in rows[0]["note"]
