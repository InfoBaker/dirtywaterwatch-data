"""Complaints to the Arkansas Division of Environmental Quality that allege livestock waste at a water
(ingest/ar_deq_complaints_livestock.py). fixtures/ar_deq_complaints_livestock/farm-word-complaints.json holds 83 real
rows of DEQ's complaint service (report.dokku.node.eeintranet.org, 2026-12-23), every field as served: each water
pollution complaint whose description holds a farm word (manure, litter, hog, swine, dairy, feedlot, cattle, cow,
lagoon, chicken or poultry house, broiler, animal waste, chicken, poultry), with a few that share a word only inside
another word or say "animal feces". In each description and address, every person's name is replaced by an invented
one, every telephone number by a 555-01xx number, every e-mail address by one at example.org, and a forwarded mail
link that carried a signature by the division's contact page.
Run from pipeline/: python -m pytest tests/test_ar_deq_complaints_livestock.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as ST  # noqa: E402
from ingest import ar_deq_complaints_livestock as A  # noqa: E402
from tests.test_farm_release import RULES  # noqa: E402
from tests.test_status import NOW, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import _ma  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ar_deq_complaints_livestock"
AT = "2026-12-23T15:00:00Z"
D = timedelta(days=1)

# the rule's answer on every fixture row
KEPT = ["00174", "00278", "00407", "00614", "00680", "01140", "01656", "01970", "01982", "02826", "03566", "03575",
        "03628", "03756", "04443", "04588", "05137", "05263", "05378", "05537", "06048", "06211", "06282", "06294",
        "06449", "06603", "06640", "06644", "06708", "06922", "06996", "07269", "07303", "07646", "07841", "07931",
        "08158"]
LEFT_OUT = {
    "odour or dust alone": ["00137"],
    "residuals of food processing": ["00138", "02005", "02352", "03240"],
    "household rubbish called litter": ["00195", "00972", "06178"],
    "dead animals alone": ["00242", "02089", "08024"],
    "no farm word": ["00510", "01287", "01473", "01646", "02051", "02929", "04037", "06132"],
    "no livestock waste named": ["00845", "00885", "01316", "01657", "01810", "04395", "04956", "05321", "06049",
                                 "06395", "06431", "06855", "06977", "07218", "07361", "07832"],
    "livestock waste at no water": ["01897", "06150", "06151", "06624"],
    "construction of animal houses": ["04752", "05266", "06024", "06026", "06749", "07026", "07130"],
}


def rows() -> list[dict]:
    return json.loads((FIX / "farm-word-complaints.json").read_text(encoding="utf-8"))


def by_ref() -> dict:
    return {r["submSubmRefNum"][10:]: r for r in rows()}


REAL_HTTP_GET = A.http_get


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(A, "http_get", refuse)
    monkeypatch.setattr(A.time, "sleep", lambda s: None)


def row_with(text: str, **kw) -> dict:
    r = copy.deepcopy(by_ref()["01970"])
    r["submCmplntDescr"] = text
    r.update(kw)
    return r


# ---------------------------------------------------------------- the selection on the measurement's rows

def test_every_fixture_row_is_classified_once():
    assert sorted(KEPT + [x for v in LEFT_OUT.values() for x in v]) == sorted(by_ref())


@pytest.mark.parametrize("ref", KEPT)
def test_kept_rows(ref):
    assert A.left_out_reason(by_ref()[ref]) is None


@pytest.mark.parametrize("ref,why", [(x, k) for k, v in LEFT_OUT.items() for x in v])
def test_left_out_rows(ref, why):
    assert A.left_out_reason(by_ref()[ref]) == why


def test_step_one_the_type_includes_water_pollution():
    r = by_ref()["01970"]
    assert A.left_out_reason({**r, "siteComplaintType": "Air Pollution Complaint"}) == "not a water pollution complaint"
    assert A.left_out_reason({**r, "siteComplaintType": "Harmful Algae Bloom Complaint"}) == \
        "not a water pollution complaint"
    assert A.left_out_reason({**r, "siteComplaintType": "Air Pollution Complaint,Water Pollution Complaint"}) is None


def test_a_complaint_received_before_the_search_starts_is_left_out():
    r = by_ref()["01970"]
    assert A.left_out_reason({**r, "submRcvdDate": "2024-10-21T00:00:00.0000000-05:00"}) == \
        "received before the search's start"
    assert A.left_out_reason({**r, "submRcvdDate": "2024-10-22T00:00:00.0000000-05:00"}) is None


@pytest.mark.parametrize("text", [
    "Turkey litter stored in open field by road so when it rains it drains into the road, down the gully.",
    "Manure is piled next to the creek.",
    "The neighbor spreads hog waste and it runs into Mill Creek.",
    "Chicken litter is dumped on the field. When it rains the runoff goes into the pond.",
    "A pile of chicken litter sits there. It is about six feet tall. I think the run off will run into my pond.",
    "The dairy lagoon overflowed into the ditch behind the barn.",
    "There is a hog pen in the creek bottom. The feces is polluting our creek.",
    "A neighbor has a chicken house and when it rains the runoff goes into the creek.",
    "He is discharging waste from a chicken house into a creek.",
    "The chicken farm is next to us. All of their runoff is going into Kissy Creek.",
    "Litter from the chicken houses is washing into the spring.",
    "Cow manure is close to my well.",
    "The runoff from the chicken litter could enter the river.",
    "Manure is in the creek.",
    "Hog waste is in my well.",
    "The horse lagoon overflows into a ditch.",
    "Cattle manure flows into the creek. A chicken house is being built elsewhere.",
    "Hog manure flows into Mill Creek. A processing plant sits upstream.",
    "Waste from a chicken house flows into the creek. A processing plant sits upstream.",
])
def test_livestock_waste_at_a_water_is_kept(text):
    assert A.left_out_reason(row_with(text)) is None


@pytest.mark.parametrize("text,why", [
    ("Trash and litter wash into Smith Creek when it rains.", "household rubbish called litter"),
    ("Litter and trash bags wash into the creek by the chicken houses.", "no livestock waste named"),
    ("The smell of chicken litter spread on fields is all over the county.", "odour or dust alone"),
    ("The neighbor dumps dead cattle in the pond.", "dead animals alone"),
    ("Denali trucks leak sludge from the lagoon near the creek.", "residuals of food processing"),
    ("Chicken waste is washed down towards the outlet of the plant and reaches the creek.",
     "residuals of food processing"),
    ("Four poultry houses are being built; litter could run off into the creek.", "construction of animal houses"),
    ("Poultry litter is stacked outside uncovered and has been rained on.", "livestock waste at no water"),
    ("Storm water collects animal feces and oil and runs into the pond.", "no farm word"),
    ("The pond receives human feces from a camper and it runs into the creek.", "no farm word"),
    ("Tyson chicken houses are draining my pond.", "no livestock waste named"),
    ("The diesel runs into a field with cattle and a creek.", "no livestock waste named"),
    ("Chicken litter was spread on the field as well.", "livestock waste at no water"),
    ("Manure is stored indoors. A diesel spill flows into the creek.", "livestock waste at no water"),
    ("A hog farm leaks diesel into the creek.", "no livestock waste named"),
    ("Manure did not reach the creek.", "livestock waste at no water"),
    ("No manure entered the ditch.", "livestock waste at no water"),
    ("No sheep droppings are in the creek.", "livestock waste at no water"),
])
def test_what_is_left_out_and_why(text, why):
    assert A.left_out_reason(row_with(text)) == why


def test_the_selection_quotes_the_sentences_that_met_it():
    s = A.select(by_ref()["00174"]["submCmplntDescr"])
    assert s["kept"] and s["materials"] == ["chicken waste"]
    assert s["sentences"] == [
        "For 2 years they have been dumping chicken waste all over the property in several wheel barrels, When it "
        "rains the runoff goes into Cincinnati Creek"]


# ---------------------------------------------------------------- the record

def saved(row: dict, **kw) -> dict:
    return {"row": row, "first_seen_at": AT, "last_seen_at": AT, **kw}


def test_a_record_is_a_complaint_with_no_water_answer_no_water_name_and_no_start():
    row = by_ref()["01970"]
    r, why = A.record(row["submSubmRefNum"], saved(row), AT)
    assert why is None
    assert r["event_id"] == "ar-deq-complaints-livestock:COMPLAINT-01970"
    assert r["event_type"] == "farm_release" and r["status"] == "unknown"
    assert r["farm"] == {"record_kind": "complaint", "animal": "poultry", "water_reached": "not stated",
                         "material_as_written": "Turkey litter",
                         "animal_basis": "the complainant's livestock waste words: \"Turkey litter\""}
    assert r["waterbody_text"] is None and r["lat"] is None and r["discharger_id"] is None
    assert r["started_at"] is None and r["ended_at"] is None
    assert r["reported_at"] == "2025-05-15T00:00:00-05:00" and r["time_precision"] == "day"
    assert r["raw"]["reported_precision"] == "day" and r["raw"]["received_day"] == "2025-05-15"
    assert "reached_water" not in r["raw"]


def test_the_record_keeps_the_complainants_words_county_and_address_as_written():
    row = by_ref()["01970"]
    r, _ = A.record(row["submSubmRefNum"], saved(row), AT)
    raw = r["raw"]
    assert raw["complainant_description"] == row["submCmplntDescr"]
    assert raw["description_label"] == "The complainant's description, as submitted to the division"
    assert raw["county"] == "Marion County" and raw["site_address"] == "Turkey barns on MC8036, Peel, AR, 72668"
    assert raw["complaint_type"] == "Water Pollution Complaint" and raw["state"] == "AR"
    assert raw["selection_words"] == [row["submCmplntDescr"].rstrip(".")]
    assert raw["row"] == row


def test_the_internal_site_link_stays_in_raw_and_the_record_links_the_public_search():
    row = by_ref()["01970"]
    r, _ = A.record(row["submSubmRefNum"], saved(row), AT)
    assert r["source_url"] == "https://adeq.state.ar.us/complaints/searches/"
    assert r["raw"]["internal_site_link"].startswith("https://seek.ee.arkansas.gov/int/ncore//site/edit/detail?siteId=")
    assert "seek.ee.arkansas.gov" not in json.dumps({k: v for k, v in r.items() if k != "raw"})


def test_a_record_names_no_operation_and_says_whose_words_it_holds():
    for ref in KEPT:
        row = by_ref()[ref]
        r, _ = A.record(row["submSubmRefNum"], saved(row), AT)
        assert "facility_as_written" not in r["farm"] and r["discharger_name"] is None
        assert r["authority"] == "Arkansas Division of Environmental Quality"
        assert r["raw"]["record_note"] == A.RECORD_NOTE


def test_a_waste_word_is_listed_once():
    row = by_ref()["05378"]
    r, _ = A.record(row["submSubmRefNum"], saved(row), AT)
    assert r["farm"]["material_as_written"] == "Poultry litter"


def test_an_operation_release_names_no_material():
    row = by_ref()["06996"]
    r, _ = A.record(row["submSubmRefNum"], saved(row), AT)
    assert r["farm"]["material_as_written"] == "chicken manuer"
    row = by_ref()["06640"]
    r, _ = A.record(row["submSubmRefNum"], saved(row), AT)
    assert "material_as_written" not in r["farm"] and r["farm"]["animal"] == "poultry"


def test_a_gone_complaint_and_a_kept_field_are_named():
    row = by_ref()["01970"]
    r, _ = A.record(row["submSubmRefNum"], saved(row, gone_at="2026-12-30T15:00:00Z",
                                                  kept_fields={"siteSiteAddr": "2026-12-23"}), AT)
    assert r["raw"]["no_longer_listed_since"] == "2026-12-30"
    assert r["raw"]["fields_from_an_earlier_read"] == {"siteSiteAddr": "2026-12-23"}


# ---------------------------------------------------------------- the service

class Resp:
    def __init__(self, body: bytes, status=200, headers=None, redirect=False):
        self.body, self.status_code, self.headers, self.is_redirect = body, status, headers or {}, redirect

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


def newest_first(rs: list[dict]) -> list[dict]:
    return sorted(rs, key=lambda r: r["submRcvdDate"][:10], reverse=True)


class Service:
    """The service's answers, newest first, PAGE rows a call, each call counted; change(skip, body) alters one."""

    def __init__(self, monkeypatch, data=None, count=None, change=None):
        self.data = newest_first(data if data is not None else rows())
        self.count, self.change, self.seen = count, change, []

        def get(url, *, params, headers, **kw):
            assert url == A.SERVICE and kw.get("stream") is True and kw.get("allow_redirects") is False
            assert headers["Origin"] == "https://adeq.state.ar.us"
            assert headers["Referer"] == "https://adeq.state.ar.us/complaints/searches/"
            assert params["sortby"] == "submRcvdDate,desc" and params["top"] == str(A.PAGE)
            skip = int(params["skip"])
            self.seen.append(skip)
            body = {"count": self.count if self.count is not None else len(self.data),
                    "data": self.data[skip:skip + A.PAGE]}
            if self.change:
                got = self.change(skip, body)
                if isinstance(got, Resp):
                    return got
                body = got
            return Resp(json.dumps(body).encode())
        monkeypatch.setattr(A, "http_get", get)


@pytest.fixture
def small_pages(monkeypatch):
    monkeypatch.setattr(A, "PAGE", 10)


def run(tmp_path, at=AT, *extra):
    out = tmp_path / "out.json"
    rc = A.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out), "--raw-dir",
                 str(tmp_path / "raw"), *extra])
    return rc, json.loads(out.read_text())


def state_of(tmp_path) -> dict:
    return json.loads((tmp_path / "s.json").read_text())


def test_the_first_run_reads_every_page_and_checks_the_count(tmp_path, monkeypatch, small_pages):
    t = Service(monkeypatch)
    rc, d = run(tmp_path)
    assert rc == 0 and d["ok"] is True
    assert t.seen == list(range(0, 90, 10)) and d["meta"]["requests"] == 9
    assert {r["source_record_id"][10:] for r in d["records"]} == set(KEPT)
    assert d["meta"]["left_out"] == {A.LEFT_OUT_WORDS[k]: len(v) for k, v in sorted(LEFT_OUT.items())}
    assert all(r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
               for r in d["records"])
    assert state_of(tmp_path)["service"]["whole_count"] == 83


def test_a_second_run_neither_duplicates_nor_loses(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch)
    run(tmp_path)
    t = Service(monkeypatch)
    rc, d = run(tmp_path, "2026-12-24T16:00:00Z")
    assert d["ok"] is True and t.seen == [0]          # a daily read: the newest page reaches the saved days
    assert sorted(r["source_record_id"][10:] for r in d["records"]) == sorted(KEPT)
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z")
    assert d["ok"] is True and d["meta"]["requests"] == 0 and len(d["records"]) == len(KEPT)


def test_a_daily_read_adds_a_new_complaint_and_marks_none_gone(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch)
    run(tmp_path)
    new = row_with("Hog manure is running into Big Creek.", submSubmRefNum="COMPLAINT-08300",
                   submRcvdDate="2026-12-24T00:00:00.0000000-06:00", datasetId="1")
    data = [new] + [r for r in rows() if r["submSubmRefNum"] != "COMPLAINT-08158"]
    Service(monkeypatch, data=data)
    rc, d = run(tmp_path, "2026-12-24T16:00:00Z")
    ids = {r["source_record_id"] for r in d["records"]}
    assert "COMPLAINT-08300" in ids and "COMPLAINT-08158" in ids
    assert not any(r["raw"].get("no_longer_listed_since") for r in d["records"])


def test_a_whole_read_marks_a_complaint_gone_and_keeps_it(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch)
    run(tmp_path)
    Service(monkeypatch, data=[r for r in rows() if r["submSubmRefNum"] != "COMPLAINT-01970"])
    rc, d = run(tmp_path, "2026-12-31T16:00:00Z")
    gone = {r["source_record_id"]: r for r in d["records"]}["COMPLAINT-01970"]
    assert d["ok"] is True and gone["raw"]["no_longer_listed_since"] == "2026-12-31"
    assert gone["raw"]["last_seen_in_source"] == "2026-12-23"
    assert d["meta"]["no_longer_listed"] == ["COMPLAINT-01970"]
    Service(monkeypatch)
    rc, d = run(tmp_path, "2027-01-08T16:00:00Z")
    back = {r["source_record_id"]: r for r in d["records"]}["COMPLAINT-01970"]
    assert "no_longer_listed_since" not in back["raw"]


def test_a_field_emptied_by_a_later_read_keeps_the_saved_value(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch)
    run(tmp_path)
    data = copy.deepcopy(rows())
    for r in data:
        if r["submSubmRefNum"] == "COMPLAINT-01970":
            r["submCmplntDescr"] = ""
            r["siteSiteAddr"] = None
    Service(monkeypatch, data=data)
    rc, d = run(tmp_path, "2026-12-31T16:00:00Z")
    rec = {r["source_record_id"]: r for r in d["records"]}["COMPLAINT-01970"]
    assert rec["raw"]["complainant_description"].startswith("Turkey litter stored")
    assert rec["raw"]["fields_from_an_earlier_read"] == {"siteSiteAddr": "2026-12-23", "submCmplntDescr": "2026-12-23"}


def _short_page(skip, body):
    if skip == 30:
        body["data"] = body["data"][:4]
    return body


def _repeat(skip, body):
    if skip == 20:
        body["data"][0] = newest_first(rows())[3]
    return body


def _count_moves(skip, body):
    if skip == 40:
        body["count"] += 1
    return body


def _too_many(skip, body):
    body["data"] = body["data"] + newest_first(rows())[60:61] if skip == 0 else body["data"]
    return body


def _no_field(skip, body):
    if skip == 10:
        del body["data"][2]["siteSiteCnty"]
    return body


def _not_text(skip, body):
    if skip == 10:
        body["data"][2]["submCmplntDescr"] = {"text": "x"}
    return body


def _bad_day(skip, body):
    if skip == 10:
        body["data"][2]["submRcvdDate"] = "5/15/2025"
    return body


def _no_ref(skip, body):
    if skip == 10:
        body["data"][2]["submSubmRefNum"] = "01970"
    return body


def _no_count(skip, body):
    return {"data": body["data"]}


def _a_list(skip, body):
    return body["data"]


def _refused(skip, body):
    return Resp(b"Forbidden", status=403)


def _redirect(skip, body):
    return Resp(b"", status=302, redirect=True)


def _not_json(skip, body):
    return Resp(b"<html>sign in</html>")


def _too_big(skip, body):
    return Resp(b"{}", headers={"Content-Length": str(A.MAX_BYTES + 1)})


@pytest.mark.parametrize("change,word", [
    (_short_page, "short answer"), (_repeat, "repeats a reference number"), (_count_moves, "count changed"),
    (_too_many, "more rows than were asked for"), (_no_field, "without siteSiteCnty"), (_not_text, "is not text"),
    (_bad_day, "received day"), (_no_ref, "reference number"), (_no_count, "no count"),
    (_a_list, "not an object"), (_refused, "HTTP 403"), (_redirect, "redirect"), (_not_json, "did not answer JSON"),
    (_too_big, "more than"),
])
def test_a_faulty_answer_fails_the_read_and_keeps_the_saved(tmp_path, monkeypatch, small_pages, change, word):
    Service(monkeypatch)
    run(tmp_path)
    before = state_of(tmp_path)["complaints"]
    Service(monkeypatch, change=change)
    rc, d = run(tmp_path, "2026-12-31T16:00:00Z")
    assert d["ok"] is False and word in d["error"]
    assert len(d["records"]) == len(KEPT)
    after = state_of(tmp_path)
    assert after["complaints"] == before and not any(r.get("gone_at") for r in after["complaints"].values())
    assert after["service"]["last_failure"]["kind"] == "whole"
    # the failure stays in the output of the next runs until a read succeeds
    rc, d = run(tmp_path, "2026-12-31T17:00:00Z")
    assert d["ok"] is False and d["meta"]["requests"] == 0 and "failed" in d["error"]


def test_a_first_read_that_fails_writes_no_records_and_saves_nothing(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch, change=_refused)
    rc, d = run(tmp_path)
    assert rc == 1 and d["ok"] is False and d["records"] == [] and "HTTP 403" in d["error"]
    assert not state_of(tmp_path).get("complaints")


def test_a_short_count_is_refused_and_a_slightly_shorter_one_taken(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch)
    run(tmp_path)
    short = newest_first(rows())[:70]
    Service(monkeypatch, data=short)
    rc, d = run(tmp_path, "2026-12-31T16:00:00Z")
    assert d["ok"] is False and "short answer" in d["error"]
    assert not any(r.get("gone_at") for r in state_of(tmp_path)["complaints"].values())
    Service(monkeypatch, data=newest_first(rows())[:78])
    rc, d = run(tmp_path, "2027-01-01T16:00:00Z", "--whole")
    assert d["ok"] is True and len(d["records"]) == len(KEPT)
    assert len(d["meta"]["no_longer_listed"]) == sum(1 for r in newest_first(rows())[78:]
                                                     if A.left_out_reason(r) is None)


def test_an_empty_whole_read_is_refused(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch)
    run(tmp_path)
    Service(monkeypatch, data=[], count=0)
    rc, d = run(tmp_path, "2026-12-31T16:00:00Z")
    assert d["ok"] is False and len(d["records"]) == len(KEPT)


def test_a_whole_read_past_its_time_limit_fails_and_saves_nothing(tmp_path, monkeypatch, small_pages):
    clock = iter(range(0, 10000, 400))
    monkeypatch.setattr(A.time, "monotonic", lambda: next(clock))
    t = Service(monkeypatch)
    rc, d = run(tmp_path)
    assert t.seen == [0, 10, 20] and d["ok"] is False and "passed 1500 seconds" in d["error"]
    assert not state_of(tmp_path).get("complaints")


def test_a_daily_read_stops_at_its_page_cap(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch)
    run(tmp_path)
    new = [row_with("Manure runs into the creek.", submSubmRefNum=f"COMPLAINT-0{9000 + i}", datasetId=str(i),
                    submRcvdDate="2026-12-24T00:00:00.0000000-06:00") for i in range(40)]
    t = Service(monkeypatch, data=new + rows())
    rc, d = run(tmp_path, "2026-12-24T16:00:00Z")
    assert t.seen == [0, 10, 20] and d["meta"]["requests"] == 3 and d["ok"] is True


def test_the_cadence(tmp_path):
    assert A.due({}, AT) == "whole"
    s = {"complaints": {"x": {}}, "service": {"attempt_at": AT, "whole_at": AT}}
    assert A.due(s, "2026-12-24T10:00:00Z") is None
    assert A.due(s, "2026-12-24T11:00:00Z") == "daily"
    assert A.due(s, "2026-12-30T11:00:00Z") == "whole"
    assert A.due(s, "2026-12-23T16:00:00Z", whole_asked=True) == "whole"


def test_saved_pages_replay_as_a_whole_read(tmp_path):
    data = newest_first(rows())
    p = tmp_path / "p0.json"
    p.write_text(json.dumps({"count": len(data), "data": data}))
    rc, d = run(tmp_path, AT, "--pages", str(p))
    assert rc == 0 and d["ok"] is True and len(d["records"]) == len(KEPT) and d["meta"]["requests"] == 0


# ---------------------------------------------------------------- status

def build(records, monkeypatch):
    monkeypatch.setattr(ST, "_RULES", RULES)
    w = world(tmp_events(records))
    w["reaches"] = {}
    return ST.build(now=NOW, write=False, state_outlines=_ma(), **w)


def test_status_a_complaint_colours_nothing_even_on_a_named_water(monkeypatch):
    row = by_ref()["01970"]
    r, _ = A.record(row["submSubmRefNum"], saved(row), AT)
    r = copy.deepcopy(r)
    r["raw"] = {**r["raw"], "state": "MA"}
    r.update(reported_at=iso(NOW - 2 * D), water_slugs=["other-pond-ma"], water_match="name")
    assert ST.event_intervals(r, "MA", NOW) == []
    st, _ = build([r], monkeypatch)
    assert st["waters"].get("other-pond-ma", {}).get("status", "grey") == "grey"
    assert st["placements"][r["event_id"]].get("unconfirmed_complaint")


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_the_law_entry_and_the_register_row_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    src = (root / "data" / "sources" / f"{A.SOURCE_ID}.yaml").read_text()
    assert f'id: "{A.SOURCE_ID}"' in src and 'event_types: ["farm_release"]' in src
    assert "submitted on or after October 23rd, 2024, will be viewable in this search" in src
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert A.SOURCE_ID in law["AR"]["read_by_site"]
    reg = json.loads((root / "data" / "notice-channels" / "ar.json").read_text())
    rows_ = reg["channels"] if isinstance(reg, dict) else reg
    row = next(r for r in rows_ if r["id"] == "ar-deq-seek-complaints")
    assert row["feed_source_id"] == A.SOURCE_ID and A.SOURCE_ID in row["sources"]
    assert row["unmonitored_reason"] == "feed_ingested"
    assert "ar_deq_complaints_livestock" in (root / "Makefile").read_text()


# ---------------------------------------------------------------- reads that end short, and saved fields

def test_a_short_daily_page_fails_and_keeps_the_saved(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch)
    run(tmp_path)
    Service(monkeypatch, change=lambda skip, body: {**body, "data": body["data"][:1]})
    rc, d = run(tmp_path, "2026-12-24T16:00:00Z")
    assert d["ok"] is False and "short answer" in d["error"] and len(d["records"]) == len(KEPT)


def test_a_daily_read_cut_at_its_cap_makes_the_next_run_a_whole_read(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch)
    run(tmp_path)
    new = [row_with("Manure runs into the creek.", submSubmRefNum=f"COMPLAINT-0{9000 + i}", datasetId=str(i),
                    submRcvdDate="2026-12-24T00:00:00.0000000-06:00") for i in range(40)]
    Service(monkeypatch, data=new + rows())
    run(tmp_path, "2026-12-24T16:00:00Z")
    svc = state_of(tmp_path)["service"]
    assert svc["whole_due"] is True and svc["newest_day"] == "2026-12-14"
    t = Service(monkeypatch, data=new + rows())
    rc, d = run(tmp_path, "2026-12-25T13:00:00Z")
    assert t.seen == list(range(0, 130, 10)) and d["ok"] is True
    ids = {r["source_record_id"] for r in d["records"]}
    assert all(r["submSubmRefNum"] in ids for r in new)
    svc = state_of(tmp_path)["service"]
    assert "whole_due" not in svc and svc["newest_day"] == "2026-12-24"


def test_a_corrected_type_withdraws_a_saved_complaint(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch)
    run(tmp_path)
    data = copy.deepcopy(rows())
    for r in data:
        if r["submSubmRefNum"] == "COMPLAINT-01970":
            r["siteComplaintType"] = "Air Pollution Complaint"
    Service(monkeypatch, data=data)
    rc, d = run(tmp_path, "2026-12-31T16:00:00Z")
    assert "COMPLAINT-01970" not in {r["source_record_id"] for r in d["records"]}
    assert d["meta"]["left_out"]["a complaint of a type outside water pollution"] == 1
    assert state_of(tmp_path)["complaints"]["COMPLAINT-01970"]["row"]["siteComplaintType"] == "Air Pollution Complaint"


def test_every_field_given_empty_or_a_cut_description_keeps_the_saved_value(tmp_path, monkeypatch, small_pages):
    Service(monkeypatch)
    run(tmp_path)
    data = copy.deepcopy(rows())
    full = by_ref()["08158"]["submCmplntDescr"]
    for r in data:
        if r["submSubmRefNum"] == "COMPLAINT-01970":
            r.update(siteSiteurl=None, submStatus=None, datasetId="", submRefFormTypeDescr=None)
        if r["submSubmRefNum"] == "COMPLAINT-08158":
            r["submCmplntDescr"] = full[:30]
    Service(monkeypatch, data=data)
    rc, d = run(tmp_path, "2026-12-31T16:00:00Z")
    by = {r["source_record_id"]: r for r in d["records"]}
    assert by["COMPLAINT-01970"]["raw"]["internal_site_link"].startswith("https://seek.ee.arkansas.gov/")
    assert by["COMPLAINT-01970"]["raw"]["deq_status"] == "Completed"
    assert set(by["COMPLAINT-01970"]["raw"]["fields_from_an_earlier_read"]) == {
        "siteSiteurl", "submStatus", "datasetId", "submRefFormTypeDescr"}
    assert by["COMPLAINT-08158"]["raw"]["complainant_description"] == full
    assert by["COMPLAINT-08158"]["raw"]["fields_from_an_earlier_read"] == {"submCmplntDescr": "2026-12-23"}


@pytest.mark.parametrize("value,day", [
    ("2025-05-15T00:00:00.0000000-05:00", "2025-05-15"), ("2025-05-15T00:00:00Z", "2025-05-15"),
    ("2025-05-15T00:00:00-99:99", None), ("2025-05-15T00:00:00+15:00", None), ("2025-05-15T00:00:00-05:07", None),
    ("2025-05-15T00:00:00+12:75", None), ("2025-05-15T00:00:00+05:45", "2025-05-15"),
    ("2025-02-30T00:00:00-06:00", None), ("2025-05-15T08:00:00-05:00", None), ("5/15/2025", None),
])
def test_the_received_day_and_its_offset_are_checked(value, day):
    assert A.received_day(value) == day


def test_a_page_with_an_offset_no_clock_has_fails(tmp_path, monkeypatch, small_pages):
    def bad(skip, body):
        if skip == 0:
            body["data"][0]["submRcvdDate"] = "2026-12-14T00:00:00-99:99"
        return body
    Service(monkeypatch, change=bad)
    rc, d = run(tmp_path)
    assert d["ok"] is False and "received day" in d["error"]


# ---------------------------------------------------------------- the transport

def test_each_call_is_one_direct_streamed_get_with_no_redirect(monkeypatch):
    seen = []

    def fake(url, **kw):
        seen.append((url, kw))
        return Resp(json.dumps({"count": 0, "data": []}).encode())
    monkeypatch.setattr(A.requests, "get", fake)
    monkeypatch.setattr(A, "http_get", REAL_HTTP_GET)
    A.get_page(0, A.Requests(1), first=True)
    assert len(seen) == 1 and seen[0][0] == A.SERVICE
    kw = seen[0][1]
    assert kw["stream"] is True and kw["allow_redirects"] is False and "request_budget" not in kw
    assert not hasattr(A, "common_http_get") and "from common import" in Path(A.__file__).read_text()
    assert "http_get," not in Path(A.__file__).read_text().split("from common import")[1].split(")")[0]


def test_a_refusal_ends_the_read_after_one_call(tmp_path, monkeypatch, small_pages):
    calls = []

    def refused(url, **kw):
        calls.append(url)
        return Resp(b"Forbidden", status=403)
    monkeypatch.setattr(A, "http_get", refused)
    rc, d = run(tmp_path)
    assert calls == [A.SERVICE] and d["ok"] is False and "403" in d["error"]


def test_a_body_past_the_limit_is_stopped_while_it_is_received(monkeypatch):
    monkeypatch.setattr(A, "MAX_BYTES", 1000)
    read = []

    class Big(Resp):
        def iter_content(self, n):
            for _ in range(100):
                read.append(1)
                yield b"x" * 500
    monkeypatch.setattr(A, "http_get", lambda url, **kw: Big(b""))
    with pytest.raises(A.ServiceError, match="passed 1000 bytes"):
        A.get_page(0, A.Requests(1), first=True)
    assert len(read) == 3


# ---------------------------------------------------------------- the account in the record's detail

def test_the_complainants_account_is_the_records_description():
    from export import detail as DET
    row = by_ref()["01970"]
    r, _ = A.record(row["submSubmRefNum"], saved(row), AT)
    assert DET.detail_of(r) == {"report_kind": "Complaint", "description": row["submCmplntDescr"]}


def test_a_whole_read_that_corrects_the_only_saved_complaint_is_taken(tmp_path, monkeypatch, small_pages):
    one = by_ref()["01970"]
    Service(monkeypatch, data=[one])
    run(tmp_path)
    Service(monkeypatch, data=[{**one, "siteComplaintType": "Air Pollution Complaint"}])
    rc, d = run(tmp_path, "2026-12-31T16:00:00Z")
    assert d["ok"] is True and d["records"] == []
    assert d["meta"]["left_out"] == {"a complaint of a type outside water pollution": 1}
