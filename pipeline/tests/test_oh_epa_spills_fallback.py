"""Ohio EPA's spill readers read the second address, Spills2_Public layer 1, when Spills2_OpenData does not answer
(ingest/oh_epa_spills.py and ingest/oh_epa_spills_manure.py). The sewage rows here are invented, shaped like the
layers' rows; the manure answers are the saved answers in fixtures/oh_epa_spills_manure/, served again with object ids
of the second address's own. No network. Run from pipeline/: python -m pytest tests/test_oh_epa_spills_fallback.py -q
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import oh_epa_spills as SP  # noqa: E402
from ingest import oh_epa_spills_manure as O  # noqa: E402
from tests.test_oh_epa_spills_manure import AT, Service, answers, sewage_file  # noqa: E402

NOT_STARTED = {"error": {"code": 500, "message": "Service EmergResponse/Spills2_OpenData/MapServer not started ",
                         "details": []}}


# ---------------------------------------------------------------- the sewage reader

def row(oid, case, product="SEWAGE HUMAN", amount=100.0, unit="GAL", water="25 - Alum Creek", day=22):
    return {"objectid": oid, "casenumber": case, "reportedproduct": product.ljust(75), "reportedamount": amount,
            "reporteduom": unit + " ", "recovamount": 0.0, "recovunit": "UNK ", "spilldom": day, "spillmonthnum": 9,
            "spillyear": 2026, "county": "Franklin", "reporteddate": 1790085600000 + day * 86400000,
            "latitude": 39.99, "longitude": -82.99, "oepadist": "CDO", "city_twn": "25/COLUMBUS", "waterway": water}


# Spills2_OpenData: layer 0 this year's rows, layer 1 earlier years; case A has two product lines
FIRST = {0: [row(5, "2609EPA0000001"), row(9, "2609EPA0000001", "WASTE WATER", 50.0),
             row(7, "2609EPA0000002", day=23)],
         1: [row(3, "2509EPA0000003", day=10), row(4, "2509EPA0000004", "SEWAGE SLUDGE / BIOSOLIDS", day=11)]}


def sibling_rows(first=FIRST):
    """The same rows as Spills2_Public layer 1 serves them: one layer, object ids of its own, and case A's two lines
    in the other order."""
    ids = {5: 200, 9: 100, 7: 150, 3: 50, 4: 60}
    out = [dict(r, objectid=ids.get(r["objectid"], r["objectid"] + 1000)) for L in (0, 1) for r in first[L]]
    return sorted(out, key=lambda r: r["objectid"])


class Resp:
    def __init__(self, status=200, body=None, text=None):
        self.status_code, self.body, self.text = status, body, text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Server Error", response=self)

    def json(self):
        if self.text is not None:
            raise requests.exceptions.JSONDecodeError("Expecting value", self.text, 0)
        return copy.deepcopy(self.body)


def failing(kind):
    """What Spills2_OpenData answers when it does not answer."""
    def answer():
        if kind == "not started":
            return Resp(200, NOT_STARTED)
        if kind == "http 500":
            return Resp(500, {})
        if kind == "timeout":
            raise requests.ReadTimeout("read timed out")
        if kind == "not json":
            return Resp(200, text="<html><body>Service unavailable</body></html>")
        raise AssertionError(kind)
    return answer


class Ohio:
    """Both addresses, page by page (objectid > last, PAGE_SIZE rows); every request kept in `asked`."""

    def __init__(self, monkeypatch, first=FIRST, sibling=None, first_fails=None, sibling_fails=None, fail_at=0,
                 page_two=None):
        self.first, self.sibling = first, sibling_rows() if sibling is None else sibling
        self.first_fails, self.sibling_fails, self.fail_at, self.asked = first_fails, sibling_fails, fail_at, []
        self.page_two, self.pages, self.slept = page_two or {}, {}, []
        monkeypatch.setattr(SP, "http_get", self)
        monkeypatch.setattr(SP, "save_raw", lambda *a, **k: None)
        monkeypatch.setattr(SP.time, "sleep", self.slept.append)

    def __call__(self, url, get=None, timeout=None, params=None, **kw):
        m = re.match(r"https://geo\.epa\.ohio\.gov/arcgis/rest/services/EmergResponse/(\w+)/MapServer/(\d)/query$", url)
        assert m and params["outFields"] == ",".join(SP.SAFE_FIELDS) and params["where"].startswith(f"({SP.WHERE})")
        service, layer = m.group(1), int(m.group(2))
        self.asked.append((service, layer))
        n = self.pages[service, layer] = self.pages.get((service, layer), 0) + 1
        if n == 2 and (service, layer) in self.page_two:        # a failure inside the layer's paging
            return Resp(200, copy.deepcopy(self.page_two[service, layer]))
        if service == "Spills2_OpenData":
            if self.first_fails and layer >= self.fail_at:
                return failing(self.first_fails)()
            rows = self.first[layer]
        else:
            assert service == "Spills2_Public" and layer == 1
            if self.sibling_fails:
                return failing(self.sibling_fails)()
            rows = self.sibling
        last = int(re.search(r"objectid > (\d+)", params["where"]).group(1))
        page = sorted((r for r in rows if r["objectid"] > last), key=lambda r: r["objectid"])[:SP.PAGE_SIZE]
        return Resp(200, {"features": [{"attributes": r} for r in page]})


def sewage_run(tmp_path, name="events.json"):
    out = tmp_path / name
    code = SP.main(["--out", str(out)])
    return code, json.loads(out.read_text())


def published(recs):
    return {r["source_record_id"]: SP._published(r) for r in recs}


@pytest.fixture
def held(tmp_path, monkeypatch):
    """The records Spills2_OpenData gave at the last good read, in the events file the reader writes."""
    Ohio(monkeypatch)
    code, doc = sewage_run(tmp_path)
    assert code == 0 and doc["ok"] is True and doc["count"] == 4
    return doc


def test_the_first_address_answering_never_asks_the_second(tmp_path, monkeypatch, capsys):
    svc = Ohio(monkeypatch)
    code, doc = sewage_run(tmp_path)
    assert code == 0 and doc["count"] == 4
    assert svc.asked == [("Spills2_OpenData", 0), ("Spills2_OpenData", 1)]
    assert {r["raw"]["_read_from"] for r in doc["records"]} == {"Spills2_OpenData layer 0", "Spills2_OpenData layer 1"}
    assert "Spills2_Public" not in capsys.readouterr().out


@pytest.mark.parametrize("kind,label", [("not started", "service not started"), ("http 500", "HTTP 500"),
                                        ("timeout", "timeout"), ("not json", "not JSON")])
def test_each_failure_of_the_first_address_reads_the_second_with_the_same_records(tmp_path, monkeypatch, capsys, held,
                                                                                kind, label):
    capsys.readouterr()
    svc = Ohio(monkeypatch, first_fails=kind)
    code, doc = sewage_run(tmp_path)
    assert code == 0 and doc["ok"] is True and doc["count"] == 4
    assert svc.asked == [("Spills2_OpenData", 0), ("Spills2_Public", 1)]       # one failed request, then one page
    assert published(doc["records"]) == published(held["records"])
    assert {r["raw"]["_read_from"] for r in doc["records"]} == {"Spills2_Public layer 1"}
    assert all(r["source_url"] == SP.SERVICE for r in doc["records"])
    assert doc["meta"]["held_not_listed"] == 0 and doc["meta"]["first_address"].endswith(label)
    line = capsys.readouterr().out.strip()
    assert line == (f"oh-epa-spills-opendata: 4 records (Spills2_Public layer 1; Spills2_OpenData did not answer: "
                    f"{label}); 0 held cases not listed")


def test_a_failure_on_the_first_addresses_second_layer_uses_nothing_of_its_first(tmp_path, monkeypatch, held):
    changed = copy.deepcopy(FIRST)
    changed[0][2]["waterway"] = "25 - Big Walnut Creek"     # layer 0 answers, with a row the sibling does not have
    svc = Ohio(monkeypatch, first=changed, first_fails="http 500", fail_at=1)
    code, doc = sewage_run(tmp_path)
    assert svc.asked == [("Spills2_OpenData", 0), ("Spills2_OpenData", 1), ("Spills2_Public", 1)]
    assert published(doc["records"]) == published(held["records"])
    assert {r["waterbody_text"] for r in doc["records"]} == {"Alum Creek"}


PAGE_FAILURES = {"error": NOT_STARTED, "no features": {}, "empty, more remain": {"features": [],
                                                                               "exceededTransferLimit": True}}


@pytest.mark.parametrize("what", sorted(PAGE_FAILURES))
def test_a_failure_inside_the_first_addresses_paging_goes_to_the_second(tmp_path, monkeypatch, held, what):
    monkeypatch.setattr(SP, "PAGE_SIZE", 2)                 # layer 0's three rows take two pages
    changed = copy.deepcopy(FIRST)
    for r in changed[0]:
        r["waterway"] = "25 - Big Walnut Creek"             # page one answers rows the second address does not have
    svc = Ohio(monkeypatch, first=changed, page_two={("Spills2_OpenData", 0): PAGE_FAILURES[what]})
    code, doc = sewage_run(tmp_path)
    assert code == 0 and doc["ok"] is True
    assert svc.asked[:3] == [("Spills2_OpenData", 0), ("Spills2_OpenData", 0), ("Spills2_Public", 1)]
    assert published(doc["records"]) == published(held["records"])
    assert {r["waterbody_text"] for r in doc["records"]} == {"Alum Creek"}


@pytest.mark.parametrize("what", sorted(PAGE_FAILURES))
def test_a_failure_inside_the_second_addresses_paging_is_a_failed_read(tmp_path, monkeypatch, held, what):
    monkeypatch.setattr(SP, "PAGE_SIZE", 2)                 # the second address's five rows take three pages
    Ohio(monkeypatch, first_fails="not started", page_two={("Spills2_Public", 1): PAGE_FAILURES[what]})
    code, doc = sewage_run(tmp_path)
    assert code == 1 and doc["ok"] is False and doc["records"] == held["records"]


def test_one_second_before_every_request(tmp_path, monkeypatch, held):
    monkeypatch.setattr(SP, "PAGE_SIZE", 2)
    svc = Ohio(monkeypatch, first_fails="http 500", fail_at=1)
    sewage_run(tmp_path)
    assert len(svc.asked) == 6 and svc.slept == [SP.PAUSE_S] * 6 and SP.PAUSE_S == 1.0     # 2 + 1 failed + 3 pages


def test_a_held_case_keeps_its_product_when_an_unrelated_field_is_corrected(tmp_path, monkeypatch, held):
    rows = sibling_rows()
    for r in rows:
        if r["casenumber"] == "2609EPA0000001":
            r["waterway"] = "25 - Big Walnut Creek"         # corrected on both rows, which come in the other order
    Ohio(monkeypatch, sibling=rows, first_fails="not started")
    _, doc = sewage_run(tmp_path)
    b = next(r for r in doc["records"] if r["source_record_id"] == "2609EPA0000001")
    assert b["material"] == "human sewage" and b["volume_gal"] == 100 and b["waterbody_text"] == "Big Walnut Creek"


def test_a_case_held_with_four_rows_and_read_with_two_keeps_its_product(tmp_path, monkeypatch):
    both = copy.deepcopy(FIRST)             # the case listed in both layers of the first address
    both[1] += [dict(r, objectid=r["objectid"] + 20) for r in FIRST[0] if r["casenumber"] == "2609EPA0000001"]
    Ohio(monkeypatch, first=both)
    _, held = sewage_run(tmp_path)
    a = next(r for r in held["records"] if r["source_record_id"] == "2609EPA0000001")
    assert a["raw"]["case_rows"] == 4 and a["material"] == "human sewage"
    Ohio(monkeypatch, first_fails="not started")
    _, doc = sewage_run(tmp_path)
    b = next(r for r in doc["records"] if r["source_record_id"] == "2609EPA0000001")
    assert b["raw"]["case_rows"] == 2 and b["material"] == "human sewage" and b["volume_gal"] == 100


def test_a_case_with_two_rows_keeps_the_row_its_held_record_was_made_from(tmp_path, monkeypatch, held):
    a = next(r for r in held["records"] if r["source_record_id"] == "2609EPA0000001")
    assert a["material"] == "human sewage" and a["raw"]["case_rows"] == 2
    Ohio(monkeypatch, first_fails="not started")
    _, doc = sewage_run(tmp_path)
    b = next(r for r in doc["records"] if r["source_record_id"] == "2609EPA0000001")
    assert b["material"] == "human sewage" and b["volume_gal"] == 100
    assert b["raw"]["case_products"] == ["SEWAGE HUMAN", "WASTE WATER"]
    # a case we do not hold takes its first row in the second address's own order
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    _, doc = sewage_run(fresh)
    c = next(r for r in doc["records"] if r["source_record_id"] == "2609EPA0000001")
    assert c["material"].startswith("waste water") and c["volume_gal"] == 50


def test_a_held_case_the_second_address_does_not_list_is_kept_and_counted(tmp_path, monkeypatch, capsys, held):
    capsys.readouterr()
    rows = [r for r in sibling_rows() if r["casenumber"] != "2509EPA0000004"]
    Ohio(monkeypatch, sibling=rows, first_fails="not started")
    code, doc = sewage_run(tmp_path)
    assert code == 0 and doc["ok"] is True and doc["count"] == 4 and doc["meta"]["held_not_listed"] == 1
    old = next(r for r in held["records"] if r["source_record_id"] == "2509EPA0000004")
    assert next(r for r in doc["records"] if r["source_record_id"] == "2509EPA0000004") == old
    assert capsys.readouterr().out.strip().endswith("; 1 held cases not listed")


@pytest.mark.parametrize("keep", [[], ["2609EPA0000002"]])
def test_an_empty_or_under_half_answer_of_the_second_address_is_a_failed_read(tmp_path, monkeypatch, capsys, held,
                                                                            keep):
    capsys.readouterr()
    rows = [r for r in sibling_rows() if r["casenumber"] in keep]
    Ohio(monkeypatch, sibling=rows, first_fails="not started")
    code, doc = sewage_run(tmp_path)
    assert code == 1 and doc["ok"] is False and doc["records"] == held["records"]
    assert "short answer" in doc["error"] and doc["failed_reads"] == 1
    assert "Spills2_Public layer 1: short answer" in capsys.readouterr().err


def test_half_the_held_cases_is_enough(tmp_path, monkeypatch, held):
    rows = [r for r in sibling_rows() if r["casenumber"] in ("2609EPA0000001", "2509EPA0000003")]
    Ohio(monkeypatch, sibling=rows, first_fails="timeout")
    code, doc = sewage_run(tmp_path)
    assert code == 0 and doc["ok"] is True and doc["count"] == 4 and doc["meta"]["held_not_listed"] == 2


def test_both_addresses_failing_keeps_the_records_and_fails_the_step(tmp_path, monkeypatch, capsys, held):
    capsys.readouterr()
    Ohio(monkeypatch, first_fails="not started", sibling_fails="timeout")
    code, doc = sewage_run(tmp_path)
    assert code == 1 and doc["ok"] is False and doc["records"] == held["records"]
    assert doc["error"].startswith("layers: ") and "Spills2_Public layer 1" in doc["error"]
    err = capsys.readouterr().err.strip()
    assert err == ("oh-epa-spills-opendata: FAILED Spills2_OpenData did not answer: service not started; "
                   "Spills2_Public layer 1: timeout")
    assert "MapServer" not in err


def test_the_reader_names_its_second_address():
    assert SP.SIBLING == "https://geo.epa.ohio.gov/arcgis/rest/services/EmergResponse/Spills2_Public/MapServer"
    assert SP.SIBLING_LAYER == 1 and SP.SERVICE.endswith("/Spills2_OpenData/MapServer")


# ---------------------------------------------------------------- the manure reader

SHIFT = 100000      # the second address's object ids differ from the first's


def sibling_answers(data=None):
    """The two layers' saved answers as Spills2_Public layer 1 would give them: one layer, object ids of its own."""
    data = data or answers()
    rows = copy.deepcopy(data["0"]["rows"])
    rows["features"] = copy.deepcopy(data["0"]["rows"]["features"] + data["1"]["rows"]["features"])
    other = copy.deepcopy(data["0"]["other"])
    other["features"] = copy.deepcopy(data["0"]["other"]["features"] + data["1"]["other"]["features"])
    for f in rows["features"] + other["features"]:
        f["attributes"]["objectid"] += SHIFT
    rows["features"].sort(key=lambda f: f["attributes"]["objectid"])
    return {"count": {"count": len(rows["features"])}, "rows": rows, "other": other,
            "other_count": {"count": len(other["features"])}}


def manure_run(tmp_path, at=AT):
    args = ["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(tmp_path / "e.json"),
            "--raw-dir", str(tmp_path / "raw"), "--sewage-events", str(sewage_file(tmp_path))]
    code = O.main(args)
    return code, json.loads((tmp_path / "e.json").read_text())


def mservice(monkeypatch, data=None):
    data = data or answers()
    data["sib"] = sibling_answers(data)
    svc = Service(monkeypatch, data)
    real_get = O.get_query

    def checked(layer, params, counter, service=O.SERVICE):     # the second address is asked the 21 fields by name
        if service == O.SIBLING:
            assert layer == "1" and params.get("outFields") in (None, ",".join(O.FIELDS))
        else:
            assert params.get("outFields") in (None, "*")
        return real_get(layer, params, counter, service=service)
    monkeypatch.setattr(O, "get_query", checked)
    return svc


def lines_without_ids(r):
    return sorted(json.dumps({k: v for k, v in x.items() if k != "objectid"}, sort_keys=True)
                  for x in r["raw"]["lines"] + r["raw"]["other_lines"])


def mpublished(recs):
    return {r["source_record_id"]: SP._published(r) for r in recs}


ONE = ["count", "rows", "other_count", "other"]
LATER = "2026-12-22T18:00:00Z"          # layer 1 due again


def test_manure_first_address_answering_never_asks_the_second(tmp_path, monkeypatch):
    svc = mservice(monkeypatch)
    code, out = manure_run(tmp_path)
    assert code == 0 and out["ok"] is True and out["count"] == 289 and out["meta"]["read_from"] == "Spills2_OpenData"
    assert not any(s == "sib" for s, _ in svc.seen)
    assert {r["raw"]["_read_from"] for r in out["records"]} == {"Spills2_OpenData layer 0", "Spills2_OpenData layer 1"}


@pytest.mark.parametrize("failure,label", [
    (O.NoAnswer("the layer answered an error", NOT_STARTED["error"]), "service not started"),
    (requests.HTTPError("500 Server Error", response=Resp(500)), "HTTP 500"),
    (requests.ReadTimeout("read timed out"), "timeout"),
    (O.NoAnswer("the layer did not answer JSON", label="not JSON"), "not JSON")])
def test_manure_each_failure_reads_the_second_address_and_keeps_the_records(tmp_path, monkeypatch, capsys, failure,
                                                                            label):
    svc = mservice(monkeypatch)
    _, before = manure_run(tmp_path)
    svc.data["0"]["count"] = failure
    svc.seen.clear()
    capsys.readouterr()
    code, out = manure_run(tmp_path, LATER)
    assert code == 0 and out["ok"] is True and out["count"] == 289 and out["meta"]["errors"] == []
    assert svc.seen == [("0", "count")] + [("sib", k) for k in ONE] and out["meta"]["requests"] == 5
    assert mpublished(out["records"]) == mpublished(before["records"])         # object ids too: the held rows stay
    assert out["meta"]["left_out"] == before["meta"]["left_out"]
    assert {r["raw"]["_read_from"] for r in out["records"]} == {"Spills2_Public layer 1"}
    assert out["meta"]["read_from"] == "Spills2_Public layer 1" and out["meta"]["held_not_listed"] == 0
    assert capsys.readouterr().out.strip() == (
        f"oh-epa-spills-manure: 289 records, 25 cases left out (Spills2_Public layer 1; Spills2_OpenData did not "
        f"answer: {label}); 0 held cases not listed; 5 requests")
    st = json.loads((tmp_path / "s.json").read_text())
    assert all(L not in st["layers"] or "last_failure" not in st["layers"][L] for L in O.LAYERS)


def test_manure_a_first_read_from_the_second_address_gives_the_same_records_by_layer(tmp_path, monkeypatch):
    first = tmp_path / "first"
    first.mkdir()
    mservice(monkeypatch)
    _, ref = manure_run(first)
    svc = mservice(monkeypatch)
    svc.data["0"]["count"] = O.NoAnswer("the layer answered an error", NOT_STARTED["error"])
    _, out = manure_run(tmp_path)
    assert out["count"] == 289 and out["meta"]["left_out"] == ref["meta"]["left_out"]
    by = {r["source_record_id"]: r for r in ref["records"]}
    for r in out["records"]:
        a = by[r["source_record_id"]]
        assert lines_without_ids(r) == lines_without_ids(a)          # the same rows, with the second address's ids
        assert r["raw"]["layer"] == a["raw"]["layer"] and r["source_url"] == a["source_url"]
        for k in ("event_id", "waterbody_text", "reported_at", "volume_gal", "lat", "lon", "duplicate_of"):
            assert r[k] == a[k], k
        # with no held rows, a case's lines follow the second address's own order, so only the order may differ
        assert sorted(r["material"].split("; ")) == sorted(a["material"].split("; "))
    assert all(x["objectid"] > SHIFT for r in out["records"] for x in r["raw"]["lines"])


def test_manure_a_failure_after_the_first_layer_answered_folds_nothing_of_it(tmp_path, monkeypatch):
    svc = mservice(monkeypatch)
    manure_run(tmp_path)
    svc.data["1"]["other"] = O.NoAnswer("the layer answered an error", {"code": 500})
    svc.seen.clear()
    code, out = manure_run(tmp_path, LATER)
    assert svc.seen == [("0", k) for k in ONE] + [("1", k) for k in ONE] + [("sib", k) for k in ONE]
    assert out["meta"]["requests"] == O.MAX_REQUESTS == 12 and out["ok"] is True
    st = json.loads((tmp_path / "s.json").read_text())
    assert all(rd.get("read_from") == "Spills2_Public layer 1" for c in st["cases"].values()
               for rd in c["by_layer"].values())
    assert "error code 500" in out["meta"]["first_address"]


def test_manure_an_answer_the_checks_refuse_fails_that_layer_without_the_second_address(tmp_path, monkeypatch):
    svc = mservice(monkeypatch)
    manure_run(tmp_path)
    svc.data["1"]["rows"]["features"] = svc.data["1"]["rows"]["features"][:-1]       # fewer rows than counted
    svc.seen.clear()
    _, out = manure_run(tmp_path, LATER)
    assert not any(s == "sib" for s, _ in svc.seen) and out["ok"] is False
    assert out["meta"]["layers"]["0"]["note"].startswith("read:") and out["meta"]["layers"]["1"]["note"] == "failed"


def test_manure_a_held_case_the_second_address_does_not_list_is_kept_and_counted(tmp_path, monkeypatch, capsys):
    svc = mservice(monkeypatch)
    _, before = manure_run(tmp_path)
    sib = svc.data["sib"]
    sib["rows"]["features"] = [f for f in sib["rows"]["features"] if f["attributes"]["casenumber"] != "2611EPA0002198"]
    sib["count"] = {"count": len(sib["rows"]["features"])}
    svc.data["0"]["count"] = O.NoAnswer("the layer answered an error", NOT_STARTED["error"])
    capsys.readouterr()
    _, out = manure_run(tmp_path, LATER)
    assert out["ok"] is True and out["count"] == 289 and out["meta"]["held_not_listed"] == 1
    r = next(x for x in out["records"] if x["source_record_id"] == "2611EPA0002198")
    old = next(x for x in before["records"] if x["source_record_id"] == "2611EPA0002198")
    assert SP._published(r) == SP._published(old) and r["raw"]["_not_in_layer_since"] == LATER
    assert "; 1 held cases not listed;" in capsys.readouterr().out


def test_manure_a_case_whose_rows_changed_takes_the_second_addresses_rows(tmp_path, monkeypatch):
    svc = mservice(monkeypatch)
    manure_run(tmp_path)
    f = next(f for f in svc.data["sib"]["rows"]["features"] if f["attributes"]["casenumber"] == "2104EPA0000573")
    f["attributes"]["waterway"] = "38 - Sugar Creek"
    svc.data["0"]["count"] = O.NoAnswer("the layer answered an error", NOT_STARTED["error"])
    _, out = manure_run(tmp_path, LATER)
    r = next(x for x in out["records"] if x["source_record_id"] == "2104EPA0000573")
    assert "38 - Sugar Creek" in r["raw"]["waterway"] and "Sugar Creek" in r["waterbody_text"].split("; ")
    assert all(x["objectid"] > SHIFT for x in r["raw"]["lines"])
    kept = next(x for x in out["records"] if x["source_record_id"] == "2310EPA0001749")
    assert kept["raw"]["lines"][0]["objectid"] < SHIFT


@pytest.mark.parametrize("keep", [0, 100])
def test_manure_an_empty_or_under_half_answer_is_a_failed_read(tmp_path, monkeypatch, keep):
    svc = mservice(monkeypatch)
    _, before = manure_run(tmp_path)
    sib = svc.data["sib"]
    cases = sorted({f["attributes"]["casenumber"] for f in sib["rows"]["features"]})[:keep]
    sib["rows"]["features"] = [f for f in sib["rows"]["features"] if f["attributes"]["casenumber"] in cases]
    sib["other"]["features"] = [f for f in sib["other"]["features"] if f["attributes"]["casenumber"] in cases]
    sib["count"], sib["other_count"] = {"count": len(sib["rows"]["features"])}, {"count": len(sib["other"]["features"])}
    svc.data["0"]["count"] = O.NoAnswer("the layer answered an error", NOT_STARTED["error"])
    state_before = json.loads((tmp_path / "s.json").read_text())["cases"]
    _, out = manure_run(tmp_path, LATER)
    assert out["ok"] is False and out["count"] == 289
    assert mpublished(out["records"]) == mpublished(before["records"])
    assert json.loads((tmp_path / "s.json").read_text())["cases"] == state_before
    assert any("Spills2_Public layer 1" in e for e in out["meta"]["errors"])


def test_manure_both_addresses_failing_keeps_the_records_as_before(tmp_path, monkeypatch, capsys):
    svc = mservice(monkeypatch)
    _, before = manure_run(tmp_path)
    svc.data["0"]["count"] = O.NoAnswer("the layer answered an error", NOT_STARTED["error"])
    svc.data["sib"]["count"] = O.NoAnswer("the layer answered an error", {"code": 500})
    capsys.readouterr()
    code, out = manure_run(tmp_path, LATER)
    assert code == 0 and out["ok"] is False and out["count"] == 289
    assert mpublished(out["records"]) == mpublished(before["records"])
    assert out["meta"]["layers"]["0"]["note"] == "failed" and out["meta"]["layers"]["1"]["note"] == "failed"
    assert capsys.readouterr().out.strip() == (
        "oh-epa-spills-manure: layer 0 failed, layer 1 failed, Spills2_Public layer 1 failed: error code 500; "
        "289 records, 25 cases left out; 2 requests")
    st = json.loads((tmp_path / "s.json").read_text())
    assert st["layers"]["0"]["last_failure"]["at"] == LATER and st["layers"]["1"]["last_failure"]["at"] == LATER


def test_manure_the_second_address_carries_every_field_the_reader_reads():
    second = ["objectid", "casenumber", "reportedproduct", "reportedamount", "reporteduom", "recovamount", "recovunit",
              "recovproducttype", "spillmonth", "spilldom", "spillyear", "spillmonthnum", "spilldoy", "county",
              "countynum", "reporteddate", "costrecov", "assignedto", "locatedxy", "latitude", "longitude", "oepadist",
              "city_twn", "waterway", "shape"]                  # Spills2_Public layer 1's fields, 2026-12-30
    first = [f["name"] for f in answers()["0"]["rows"]["fields"]]
    assert list(O.FIELDS) == first and len(first) == 21
    assert set(O.FIELDS) <= set(second) and set(O.NEEDED) <= set(O.FIELDS)
    assert set(SP.SAFE_FIELDS) <= set(second)
    assert "assignedto" not in O.FIELDS and "costrecov" not in O.FIELDS


def test_manure_a_sibling_read_after_the_new_year_keeps_each_held_case_in_its_layer(tmp_path, monkeypatch):
    svc = mservice(monkeypatch)
    manure_run(tmp_path, "2026-12-31T20:00:00Z")
    svc.data["0"]["rows"]["features"], svc.data["0"]["count"] = [], {"count": 0}
    _, before = manure_run(tmp_path, "2027-01-01T06:00:00Z")        # layer 0 empty, layer 1 not due
    assert before["ok"] is True and len(before["meta"]["not_in_layer"]) == 30
    svc.data["0"]["count"] = O.NoAnswer("the layer answered an error", NOT_STARTED["error"])
    svc.seen.clear()
    _, out = manure_run(tmp_path, "2027-01-01T07:00:00Z")
    assert ("sib", "rows") in svc.seen and out["ok"] is True and out["count"] == 289
    assert mpublished(out["records"]) == mpublished(before["records"])         # raw.layer, address and ids unchanged
    r = next(x for x in out["records"] if x["source_record_id"] == "2611EPA0002198")
    assert r["raw"]["layer"] == "Spills_CurrentYear" and r["raw"]["lines"][0]["objectid"] < SHIFT


def test_manure_runs_that_fold_no_read_count_as_failed_reads(tmp_path, monkeypatch):
    svc = mservice(monkeypatch)
    manure_run(tmp_path)
    svc.data["0"]["count"] = O.NoAnswer("the layer answered an error", NOT_STARTED["error"])
    svc.data["sib"]["count"] = requests.ReadTimeout("read timed out")
    for i, at in enumerate(("2026-12-21T22:00:00Z", "2026-12-21T23:00:00Z", "2026-12-22T00:00:00Z"), 1):
        _, out = manure_run(tmp_path, at)
        assert out["ok"] is False and out["count"] == 289 and out["failed_reads"] == i


def test_manure_a_run_that_folds_one_layer_keeps_the_partial_accounting(tmp_path, monkeypatch):
    Service(monkeypatch)
    _, first = manure_run(tmp_path)
    monkeypatch.setattr(O, "MAX_REQUESTS", 4)
    _, out = manure_run(tmp_path, LATER)             # layer 0 folded, layer 1 refused for the request budget
    assert out["ok"] is False and out["failed_reads"] == first["failed_reads"] == 0 and out["count"] == 289


def test_two_rows_alike_but_for_the_recovered_amount_keep_the_held_one():
    held = SP.to_record(dict(row(9, "2609EPA0000009", "WASTE WATER", 0.0, "NULL"), recovamount=7.0, recovunit="SQYD "),
                        "2026-12-30T00:00:00Z", 2, ["WASTE WATER"])
    rows = [dict(row(1, "2609EPA0000009", "WASTE WATER", 0.0, "NULL"), recovamount=6000.0, recovunit="GAL "),
            dict(row(2, "2609EPA0000009", "WASTE WATER", 0.0, "NULL"), recovamount=7.0, recovunit="SQYD ")]
    assert SP.held_row(rows, held) is rows[1] and SP.held_row(rows, None) is rows[0]
