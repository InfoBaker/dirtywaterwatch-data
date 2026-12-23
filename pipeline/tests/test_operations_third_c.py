"""Readers of Texas TCEQ's feeding operation authorizations (two open data sets) and Washington WSDA's licensed dairies
(a map layer), on invented rows in each list's own columns and value forms (fixtures/operations/tx-cafo-*,
wa-dairies-*). Every name, place, number and id in them is invented. Expected mappings are written out here, never read
from the readers' own tables.
Run from pipeline/: python -m pytest tests/test_operations_third_c.py -q
"""
from __future__ import annotations

import copy
import csv
import io
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from export.operation_counts import is_drawn
from operations import base, schema, tx_tceq_cafo as TX, wa_wsda_dairies as WA

FIX = Path(__file__).parent / "fixtures" / "operations"
SOURCES = Path(__file__).resolve().parents[2] / "data" / "sources"
AT = "2026-12-22T07:41:00Z"
TX_GENERAL = (FIX / "tx-cafo-general.csv").read_bytes()
TX_INDIVIDUAL = (FIX / "tx-cafo-individual.csv").read_bytes()
TX_VIEWS = json.loads((FIX / "tx-cafo-views.json").read_text())
WA_ROWS = json.loads((FIX / "wa-dairies-rows.json").read_text())
WA_LAYER = json.loads((FIX / "wa-dairies-layer.json").read_text())
# values of columns no reader keeps: none may reach a record
TX_LEFT = ("Example Permittee", "CN6000000", "NEARTOWN", "79999", "76999", "79998", "2 MILES N OF", "POINT (", "WW92")
WA_LEFT = ("1: Example", "121 to 300", "00000000-0000", "NW")


@pytest.fixture(autouse=True)
def _boxes_and_direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def rows_of(body: bytes) -> list[dict]:
    return base.csv_rows(body)


GENERAL, INDIVIDUAL = rows_of(TX_GENERAL), rows_of(TX_INDIVIDUAL)


def tx(general=None, individual=None):
    g = GENERAL if general is None else general
    i = INDIVIDUAL if individual is None else individual
    recs, dropped, notes, withheld = TX.build(copy.deepcopy(g), copy.deepcopy(i), AT, "2026-11-26T15:00:22Z")
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def asked(rows):
    return [{k: a[k] for k in ("ObjectId", *WA.COLUMNS)} for a in rows]


def wa(rows=None):
    rows = asked(WA_ROWS) if rows is None else rows
    recs, dropped, notes, withheld = WA.build(copy.deepcopy(rows), AT, "2026-10-07T20:26:14Z")
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def with_row(rows, key, field, **change):
    return [dict(a, **change) if a[field] == key else a for a in rows]


def registry(sid):
    return yaml.safe_load((SOURCES / f"{sid}.yaml").read_text())


def strings(rec):
    return json.dumps(rec, ensure_ascii=False)


def to_csv(rows: list[dict]) -> bytes:
    s = io.StringIO()
    w = csv.DictWriter(s, list(rows[0]), quoting=csv.QUOTE_ALL, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return s.getvalue().encode()


def response(url: str, body: bytes, status: int = 200, ctype: str = "application/json") -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict({"Content-Type": ctype})
    return r


def run(mod, get, state: Path, at=AT) -> dict:
    c = base.Context(source_id=mod.SOURCE_ID, read_at=at, meter=base.Meter(), get=get, sleep=lambda s: None)
    return base.run_source(mod, c, state)


# ------------------------------------------------------------------ Texas

def test_texas_reads_both_sets_with_what_is_left_out_counted():
    recs, dropped, notes, withheld = tx()
    assert sorted(recs) == ["RN100000001", "RN100000002", "RN100000003", "RN100000004", "RN100000007",
                            "RN100000008", "RN100000009"]
    assert dropped == {"key outside its pattern": 1, "rows of one site that disagree": 2}
    assert withheld == ["RN100000005"]
    assert notes == {"rows folded into another row's operation": 2,
                     "sites with an authorization in each data set": 1,
                     "sites whose pending authorization gives other site fields (the one in force decides)": 1,
                     "operations without a point (the data sets' 0 or a blank)": 1,
                     "points outside the state's box": 1,
                     "authorization types kept as written (not spelled out by the data sets)": 3}


@pytest.mark.parametrize("key,word,status", [("RN100000001", "ACTIVE", "in_force"),
                                             ("RN100000002", "PENDING", "not_in_force"),
                                             ("RN100000007", "ACTIVE", "in_force"),
                                             ("RN100000009", "PENDING", "not_in_force")])
def test_texas_every_status_word_maps_as_written_out_here(key, word, status):
    r = tx()[0][key]
    assert (r["status_as_written"], r["norm"]["status"]) == (word, status)


@pytest.mark.parametrize("word", ["EXPIRED", "Active", "", "TERMINATED"])
def test_texas_an_unknown_status_word_stops_the_read(word):
    with pytest.raises(base.UnknownWord):
        tx(general=with_row(GENERAL, "TXG920002", "permit_no", permit_status=word))
    with pytest.raises(base.UnknownWord):        # on a row whose key is set aside too
        tx(general=with_row(GENERAL, "RN12345", "rn", permit_status=word))
    with pytest.raises(base.UnknownWord):
        tx(individual=with_row(INDIVIDUAL, "RN100000007", "rn", authorization_status=word))


def test_texas_the_list_holds_pending_authorizations_so_it_is_not_declared_current_only():
    assert "lists_only_current" not in registry("tx-tceq-cafo")


def test_texas_rows_of_one_authorization_that_differ_only_in_the_permittee_are_one_operation():
    r = tx()[0]["RN100000001"]
    assert r["permits"] == [{"number": "TXG920001", "kind_as_written": "GENERAL PERMIT AUTHORIZATION",
                             "status_as_written": "ACTIVE", "dates_as_written": {"Date Coverage Began": "2015-01-11"}}]
    assert r["link_ids"] == {"tceq_rn": "RN100000001", "tceq_permit": "TXG920001"}


def test_texas_the_record_is_the_sites_own_text_and_never_the_permittee():
    r = tx()[0]["RN100000001"]
    assert r["operation_id"] == "tx-tceq-cafo:RN100000001" and r["state"] == "TX"
    assert (r["name_as_written"], r["address_as_written"], r["address_basis"], r["town_as_written"],
            r["county_as_written"]) == ("EXAMPLE CATTLE FEEDERS", "1234 COUNTY ROAD 99", "location", "EXAMPLETOWN",
                                        "DEAF SMITH")
    assert (r["lat"], r["lon"], r["point_basis"]) == (34.812345, -102.398765, "not_stated")
    assert r["record_url"] is None and r["source_updated"] == "2026-11-26T15:00:22Z"
    assert r["norm"] == {"family": "not_stated", "status": "in_force", "class_as_listed": None}
    assert r["animals_as_written"] == [] and r["type_as_written"] is None and r["size_as_written"] is None
    for rec in tx()[0].values():
        for v in TX_LEFT:
            assert v not in strings(rec), v


def test_texas_a_site_in_both_sets_takes_status_and_site_fields_from_the_authorization_in_force():
    r = tx()[0]["RN100000004"]
    assert r["status_as_written"] == "ACTIVE" and r["norm"]["status"] == "in_force"
    assert r["name_as_written"] == "EXAMPLE NEW NAME DAIRY" and r["lon"] == -98.25      # the individual permit's
    assert r["permits"] == [
        {"number": "TXG920004", "kind_as_written": "GENERAL PERMIT AUTHORIZATION", "status_as_written": "PENDING",
         "dates_as_written": {"Date Coverage Began": "2015-01-11"}},
        {"number": "WQ0003000004", "kind_as_written": "CAFO IP", "status_as_written": "ACTIVE",
         "dates_as_written": {"Date Coverage Began": "2019-06-03"}}]
    assert r["link_ids"]["tceq_permit"] == ["TXG920004", "WQ0003000004"]


def test_texas_a_site_whose_authorizations_in_force_disagree_is_not_published():
    ind = with_row(INDIVIDUAL, "RN100000004", "rn", authorization_status="PENDING")
    gen = with_row(GENERAL, "RN100000004", "rn", permit_status="ACTIVE")
    recs = tx(gen, ind)[0]
    assert "RN100000004" in recs and recs["RN100000004"]["name_as_written"] == "EXAMPLE OLD NAME DAIRY"
    both = with_row(GENERAL, "RN100000004", "rn", permit_status="ACTIVE")
    recs, dropped, _n, withheld = tx(both, INDIVIDUAL)
    assert "RN100000004" in withheld and "RN100000004" not in recs


def test_texas_a_pending_site_with_no_address_or_date_keeps_what_it_has():
    recs = tx()[0]
    r = recs["RN100000002"]
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"]) == (None, None, None)
    assert r["permits"][0]["dates_as_written"] == {"Date Coverage Began": "2026-10-01"}
    assert recs["RN100000009"]["permits"] == [{"number": "WQ0003000009", "kind_as_written": "CAFO IP",
                                               "status_as_written": "PENDING"}]


def test_texas_a_date_with_a_time_other_than_midnight_stays_as_written():
    g = with_row(GENERAL, "RN100000002", "rn", permit_start_dt="2026-10-01T08:30:00.000")
    assert tx(g)[0]["RN100000002"]["permits"][0]["dates_as_written"] == {"Date Coverage Began": "2026-10-01T08:30:00.000"}


def test_texas_a_zero_pair_is_no_point_and_a_point_outside_the_box_is_kept_and_marked():
    recs = tx()[0]
    r = recs["RN100000003"]
    assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none") and "point_not_a_coordinate" not in r
    o = recs["RN100000008"]
    assert (o["lat"], o["lon"], o.get("point_outside_box")) == (36.9, -102.5, True)


@pytest.mark.parametrize("value", ["Unknown", "ADDRESS UNKNOWN", "TBD", "N/A", "NA", "Not Available", "NONE"])
def test_texas_a_placeholder_is_no_address_and_no_town(value):
    g = with_row(GENERAL, "RN100000001", "rn", physaddr_deliv_txt=value, physaddr_city_name=value)
    recs, _d, notes, _w = tx(g)
    r = recs["RN100000001"]
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"]) == (None, None, None)
    assert notes["placeholders left out (an address or town such as Unknown)"] == 2


@pytest.mark.parametrize("value", ["PO BOX 12", "P.O. Box 12", "RR 2 Box 12", "General Delivery"])
def test_texas_a_mail_only_address_is_never_the_sites_place(value):
    g = with_row(GENERAL, "RN100000001", "rn", physaddr_deliv_txt=value)
    r = tx(g)[0]["RN100000001"]
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"]) == (None, None, "EXAMPLETOWN")


def test_texas_each_entry_is_called_a_permit_by_the_column_its_number_comes_from():
    for r in tx()[0].values():
        for p in r["permits"]:
            assert p["kind_as_written"] in ("GENERAL PERMIT AUTHORIZATION", "CAFO IP")
            assert "registration" not in p["kind_as_written"].lower()


@pytest.mark.parametrize("which,col", [("general", "site_name"), ("general", "permit_status"), ("general", "rn"),
                                       ("individual", "latitude"), ("individual", "authorization_type")])
def test_texas_a_missing_column_fails_the_read(which, col):
    rows = [{k: v for k, v in a.items() if k != col} for a in (GENERAL if which == "general" else INDIVIDUAL)]
    with pytest.raises(base.ReadError):
        tx(**{which: rows})


def test_texas_a_coordinate_cell_that_is_not_a_number_fails_the_read():
    with pytest.raises(base.ReadError):
        tx(general=with_row(GENERAL, "RN100000001", "rn", physaddr_lat_coord="34,81"))


def test_texas_a_telephone_number_or_e_mail_address_in_a_kept_field_is_blanked_and_counted():
    g = with_row(GENERAL, "RN100000001", "rn", site_name="EXAMPLE FEEDERS 806-555-0101")
    i = with_row(INDIVIDUAL, "RN100000007", "rn", site_address="owner@example.org")
    recs, _d, notes, _w = tx(g, i)
    assert recs["RN100000001"]["name_as_written"] is None
    assert recs["RN100000007"]["address_as_written"] is None
    assert notes[base.CONTACT_NOTE] == 3          # two rows of the folded site and one row


def test_texas_ids_are_stable_across_two_reads_in_a_different_row_order():
    a = tx()[0]
    b = tx(list(reversed(GENERAL)), list(reversed(INDIVIDUAL)))[0]
    assert a == b


class Socrata:
    """The Texas Open Data Portal: each view's description, the filtered count and the filtered CSV."""

    def __init__(self, general=TX_GENERAL, individual=TX_INDIVIDUAL, count=None, views=TX_VIEWS):
        self.body = {"6pm5-am5m": general, "7fq8-wig2": individual}
        self.count, self.views, self.calls = count or {}, views, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        q = parse_qs(parts.query)
        m = re.fullmatch(r"/(api/views|resource)/([a-z0-9]{4}-[a-z0-9]{4})\.(json|csv)", parts.path)
        assert m, url
        kind, ds, ext = m.groups()
        where = {"6pm5-am5m": "starts_with(permit_no, 'TXG92')", "7fq8-wig2": "authorization_type = 'CAFO IP'"}[ds]
        if kind == "api/views":
            return response(url, json.dumps(self.views[ds]).encode())
        if ext == "json":
            assert q == {"$select": ["count(*)"], "$where": [where]}
            n = self.count.get(ds, len(base.csv_rows(self.body[ds])))
            return response(url, json.dumps([{"count": str(n)}]).encode())
        assert q == {"$where": [where], "$limit": ["10000"], "$order": [":id"]}
        return response(url, self.body[ds], ctype="text/csv")


def test_texas_a_whole_run_is_both_probes_counts_and_files_and_an_unchanged_pair_reads_nothing(tmp_path):
    get = Socrata()
    e = run(TX, get, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert len(get.calls) == 6 and e["last_run"]["requests"] == 6
    assert (e["last_run"]["rows_read"], e["last_run"]["stated_count"], e["last_run"]["count"]) == (12, 12, 7)
    assert e["last_good"]["source_updated"] == "2026-11-26T15:00:22Z"       # the later of the two
    again = Socrata()
    e2 = run(TX, again, tmp_path, at="2026-12-29T07:41:00Z")
    assert e2["last_run"]["outcome"] == "unchanged" and len(again.calls) == 2


def test_texas_a_change_in_either_set_reads_both_again(tmp_path):
    run(TX, Socrata(), tmp_path)
    views = copy.deepcopy(TX_VIEWS)
    views["7fq8-wig2"]["rowsUpdatedAt"] += 86400
    get = Socrata(views=views)
    e = run(TX, get, tmp_path, at="2026-12-29T07:41:00Z")
    assert e["last_run"]["outcome"] == "accepted" and len(get.calls) == 6


@pytest.mark.parametrize("ds", ["6pm5-am5m", "7fq8-wig2"])
def test_texas_a_count_that_differs_from_its_file_fails_and_keeps_the_last_good(tmp_path, ds):
    run(TX, Socrata(), tmp_path)
    views = copy.deepcopy(TX_VIEWS)
    views["6pm5-am5m"]["rowsUpdatedAt"] += 86400
    e = run(TX, Socrata(count={ds: 99}, views=views), tmp_path, at="2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "count_mismatch" and e["last_good"]["count"] == 7


def test_texas_a_file_cut_short_fails_the_read(tmp_path):
    cut = TX_GENERAL[:-40]
    e = run(TX, Socrata(general=cut, count={"6pm5-am5m": len(GENERAL)}), tmp_path)
    assert e["failure"] is not None and e["last_good"] is None


def test_texas_the_probe_is_none_when_either_set_gives_no_time():
    views = copy.deepcopy(TX_VIEWS)
    views["6pm5-am5m"]["rowsUpdatedAt"] = None
    c = base.Context(source_id=TX.SOURCE_ID, read_at=AT, meter=base.Meter(), get=Socrata(views=views),
                     sleep=lambda s: None)
    assert TX.probe(c) == {"source_updated": None, "source_times": None}


def test_texas_a_change_in_the_earlier_set_alone_reads_both_again(tmp_path):
    first = run(TX, Socrata(), tmp_path)
    assert json.loads((tmp_path / f"{TX.SOURCE_ID}.json").read_text())["source_times"] == {
        "general": "2026-11-26T15:00:19Z", "individual": "2026-11-26T15:00:22Z"}
    views = copy.deepcopy(TX_VIEWS)
    views["6pm5-am5m"]["rowsUpdatedAt"] -= 86400        # the general set's own time changes; the later one does not
    get = Socrata(views=views)
    e = run(TX, get, tmp_path, at="2026-12-29T07:41:00Z")
    assert e["last_good"]["source_updated"] == first["last_good"]["source_updated"]
    assert e["last_run"]["outcome"] == "accepted" and len(get.calls) == 6


def test_texas_a_saved_read_without_each_sets_time_reads_whole(tmp_path):
    run(TX, Socrata(), tmp_path)
    p = tmp_path / f"{TX.SOURCE_ID}.json"
    doc = json.loads(p.read_text())
    del doc["source_times"]
    p.write_text(json.dumps(doc))
    get = Socrata()
    e = run(TX, get, tmp_path, at="2026-12-29T07:41:00Z")
    assert e["last_run"]["outcome"] == "accepted" and len(get.calls) == 6


def test_texas_two_authorizations_of_one_site_sort_when_a_number_is_blanked_as_contact_text():
    first = next(n for n, a in enumerate(GENERAL) if a["rn"] == "RN100000001")
    g = [dict(a, permit_no="806-555-0101") if n == first else a for n, a in enumerate(GENERAL)]
    recs, _d, notes, withheld = tx(g)
    r = recs["RN100000001"]
    assert [p.get("number") for p in r["permits"]] == ["TXG920001", None]
    assert r["link_ids"]["tceq_permit"] == "TXG920001" and "RN100000001" not in withheld
    assert notes[base.CONTACT_NOTE] == 1


# ------------------------------------------------------------------ Washington

def test_washington_reads_every_row_with_what_is_left_out_counted():
    recs, dropped, notes, withheld = wa()
    assert sorted(recs) == ["9001", "9002", "9003-9004", "9005", "9006", "9007"]
    assert dropped == {"key outside its pattern": 1, "rows of one id that disagree": 2}
    assert withheld == ["9008"]
    assert notes == {"placeholders left out (an address or town such as Unknown)": 2,
                     "points outside the state's box": 1,
                     "CAFO permit numbers kept as written outside the WAG form": 1}


def test_washington_has_no_licence_status_so_every_record_is_not_stated_on_a_list_of_current_dairies():
    recs = wa()[0]
    assert {(r["status_as_written"], r["norm"]["status"]) for r in recs.values()} == {(None, "not_stated")}
    reg = registry("wa-wsda-dairies")
    assert reg["lists_only_current"] is True
    basis = reg["lists_only_current_basis"]
    assert basis["quote"].startswith("This dataset includes all active cow dairy milking facilities.")
    assert basis["read"] == "2026-12-22" and basis["url"].startswith("https://services3.arcgis.com/")
    drawn = [k for k, r in recs.items() if is_drawn(r, (), {"wa-wsda-dairies"})]
    assert sorted(drawn) == ["9001", "9002", "9003-9004", "9005", "9007"]   # 9006 is outside the box
    assert not any(is_drawn(r) for r in recs.values())        # without the declaration nothing is drawn


def test_washington_the_source_file_says_in_the_agencys_words_that_it_holds_licensed_dairies_only():
    text = re.sub(r"\s*\n#\s*", " ", (SOURCES / "wa-wsda-dairies.yaml").read_text())
    assert '"This dataset includes all active cow dairy milking facilities."' in text
    assert "licensed grade A cow milk dairy milking facilities in Washington State" in text
    assert "Licensed dairies only" in text and "covers licensed dairies only" in registry("wa-wsda-dairies")["description"]


def test_washington_the_record_is_the_dairys_own_text_size_and_point():
    r = wa()[0]["9001"]
    assert r["operation_id"] == "wa-wsda-dairies:9001" and r["state"] == "WA"
    assert (r["name_as_written"], r["address_as_written"], r["address_basis"], r["town_as_written"],
            r["county_as_written"]) == ("Example Valley Dairy", "1234 Example Rd", "location", "Exampleton", "Whatcom")
    assert (r["lat"], r["lon"], r["point_basis"], r["point_words"]) == (48.912345, -122.456789, "site", None)
    assert r["size_as_written"] == "Large" and r["norm"] == {"family": "cattle", "status": "not_stated",
                                                             "class_as_listed": None}
    assert r["record_url"] is None and r["source_updated"] == "2026-10-07T20:26:14Z"
    assert wa()[0]["9005"]["size_as_written"] == "New Licensee (Size Unknown)"
    for rec in wa()[0].values():
        for v in WA_LEFT:
            assert v not in strings(rec), v


def test_washington_each_range_column_is_an_animal_entry_in_words_with_the_layers_label():
    r = wa()[0]["9001"]
    assert r["animals_as_written"] == [
        {"label": "Current and approximate number", "kind": "Milking animals", "count": "700 to 1699"},
        {"label": "Current and approximate number", "kind": "Mature dry animals", "count": "200 to 699"},
        {"label": "Current and approximate number", "kind": "Heifers, 6 months old to fresh", "count": "300 to 999"},
        {"label": "Current and approximate number", "kind": "Calves, 0 to 6 months", "count": "150 to 299"}]
    assert wa()[0]["9002"]["animals_as_written"] == [
        {"label": "Current and approximate number", "kind": "Milking animals", "count": "1 to 37"}]
    assert wa()[0]["9005"]["animals_as_written"] == []
    assert wa()[0]["9006"]["animals_as_written"][0]["count"] == "6840 and above"


def test_washington_the_cafo_permit_is_a_permit_line_with_the_layers_words_and_decides_nothing_for_the_record():
    recs = wa()[0]
    kind = "Confined Animal Feeding Operation (CAFO) permit"
    assert recs["9001"]["permits"] == [{"number": "WAG990001", "kind_as_written": kind, "status_as_written": "Active"}]
    assert recs["9003-9004"]["permits"] == [{"number": "WAG990003", "kind_as_written": kind,
                                             "status_as_written": "Inactive"}]
    assert recs["9006"]["permits"] == [{"kind_as_written": kind, "status_as_written": "Inactive"}]
    assert recs["9002"]["permits"] == []
    assert recs["9001"]["link_ids"] == {"wsda_ag_id": "9001", "cafo_permit": "WAG990001"}
    assert recs["9007"]["link_ids"] == {"wsda_ag_id": "9007"}           # 990007: kept on the line, no link
    assert recs["9007"]["permits"][0]["number"] == "990007"
    assert recs["9003-9004"]["norm"]["status"] == "not_stated"


@pytest.mark.parametrize("word", ["Expired", "ACTIVE", "Pending", "N/A"])
def test_washington_an_unknown_cafo_status_word_stops_the_read(word):
    rows = with_row(asked(WA_ROWS), "9001", "AG_ID", CAFO_Status=word)
    with pytest.raises(base.UnknownWord):
        wa(rows)
    with pytest.raises(base.UnknownWord):            # on a row whose key is set aside too
        wa(with_row(asked(WA_ROWS), "ABC-1", "AG_ID", CAFO_Status=word))


@pytest.mark.parametrize("word", ["Inactive", "Active", "Revoked", "360-555-0101"])
def test_washington_any_value_in_the_licence_status_column_stops_the_read(word):
    with pytest.raises(base.UnknownWord) as e:
        wa(with_row(asked(WA_ROWS), "9001", "AG_ID", DNMA_Status=word))
    assert str(e.value) == "a licence status (DNMA_Status) the reader does not know" and word not in str(e.value)


def test_washington_the_licence_status_column_is_asked_for_on_every_read(tmp_path):
    get = Layer()
    assert run(WA, get, tmp_path)["failure"] is None
    pages = [u for u in get.calls if "/query" in u and "returnCountOnly" not in u]
    assert pages and all("DNMA_Status" in parse_qs(urlsplit(u).query)["outFields"][0].split(",") for u in pages)
    rows = [dict(a, DNMA_Status="Inactive") if a["AG_ID"] == "9002" else a for a in WA_ROWS]
    e = run(WA, Layer(rows=rows, layer=dict(WA_LAYER, editingInfo={"dataLastEditDate": 1795404774824})), tmp_path,
            at="2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "unknown_word" and e["last_good"]["count"] == 6


def test_washington_a_placeholder_is_no_address_and_no_town():
    r = wa()[0]["9005"]
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"], r["county_as_written"]) == \
        (None, None, None, "Grant")


@pytest.mark.parametrize("value", ["PO Box 77", "P.O. BOX 77", "RR 1 Box 5"])
def test_washington_a_mail_only_address_is_never_the_dairys_place(value):
    r = wa(with_row(asked(WA_ROWS), "9002", "AG_ID", S_Address=value))[0]["9002"]
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"]) == (None, None, "Sampleville")


def test_washington_a_point_outside_the_box_is_kept_and_marked_and_a_missing_pair_is_none():
    recs = wa()[0]
    assert (recs["9006"]["lat"], recs["9006"].get("point_outside_box")) == (45.3, True)
    r = wa(with_row(asked(WA_ROWS), "9002", "AG_ID", Lat=None))[0]["9002"]
    assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")


@pytest.mark.parametrize("key", ["ABC-1", "12345678", "1-2-3-4-5-6", "", None, " 9009"])
def test_washington_a_key_outside_its_pattern_is_not_published_and_never_named(key):
    rows = with_row(asked(WA_ROWS), "9002", "AG_ID", AG_ID=key)
    recs, dropped, _n, withheld = wa(rows)
    assert "9002" not in recs and dropped["key outside its pattern"] == 2 and str(key) not in withheld


@pytest.mark.parametrize("col", ["AG_ID", "Business_Name", "S_Address", "CAFO_Status", "R_Current_Milking", "Lat"])
def test_washington_a_missing_column_fails_the_read(col):
    rows = [{k: v for k, v in a.items() if k != col} for a in asked(WA_ROWS)]
    with pytest.raises(base.ReadError):
        wa(rows)


@pytest.mark.parametrize("col,value", [("Lat", "48.5"), ("R_Current_Milking", 200), ("AG_ID", 9001)])
def test_washington_a_retyped_column_fails_the_read(col, value):
    with pytest.raises(base.ReadError):
        wa(with_row(asked(WA_ROWS), "9001", "AG_ID", **{col: value}))


def test_washington_a_telephone_number_in_a_kept_field_is_blanked_and_counted():
    recs, _d, notes, _w = wa(with_row(asked(WA_ROWS), "9001", "AG_ID", Business_Name="Example Dairy (360) 555-0101"))
    assert recs["9001"]["name_as_written"] is None and notes[base.CONTACT_NOTE] == 1


def test_washington_ids_are_stable_across_two_reads_in_a_different_row_order():
    assert wa()[0] == wa(list(reversed(asked(WA_ROWS))))[0]


class Layer:
    """The WSDA layer answering its description, the count and offset pages, with only the columns asked for."""

    def __init__(self, rows=WA_ROWS, layer=WA_LAYER, short=False, count=None):
        self.layer, self.rows = layer, sorted(rows, key=lambda a: a["ObjectId"])
        self.fields = {f["name"]: f for f in layer["fields"]}
        self.short, self.count, self.calls = short, count, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, json.dumps(self.layer).encode())
        if q.get("returnCountOnly") == "true":
            return response(url, json.dumps({"count": self.count or len(self.rows)}).encode())
        assert q["orderByFields"] == "ObjectId ASC"
        want = q["outFields"].split(",")
        assert set(want) == {"ObjectId", *WA.COLUMNS}
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        page = [{k: a[k] for k in want} for a in self.rows[off:off + n]]
        if self.short:
            page = page[:-1]
        return response(url, json.dumps({"fields": [self.fields[k] for k in want],
                                         "features": [{"attributes": a} for a in page]}).encode())


def test_washington_a_whole_run_reads_the_named_columns_and_skips_an_unchanged_layer(tmp_path):
    get = Layer()
    e = run(WA, get, tmp_path)
    assert e["failure"] is None and len(get.calls) == 3
    assert (e["last_run"]["rows_read"], e["last_run"]["stated_count"], e["last_run"]["count"]) == (9, 9, 6)
    assert e["last_good"]["source_updated"] == "2026-10-07T20:26:14Z"
    again = Layer()
    assert run(WA, again, tmp_path, at="2026-12-29T07:41:00Z")["last_run"]["outcome"] == "unchanged"
    assert len(again.calls) == 1


def test_washington_a_page_cut_short_or_a_count_that_differs_fails_and_keeps_the_last_good(tmp_path):
    run(WA, Layer(), tmp_path)
    layer = dict(WA_LAYER, editingInfo={"dataLastEditDate": 1795404774824})
    e = run(WA, Layer(layer=layer, short=True), tmp_path, at="2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "page_short" and e["last_good"]["count"] == 6
    e = run(WA, Layer(layer=layer, count=12), tmp_path, at="2026-12-30T07:41:00Z")
    assert e["failure"]["kind"] in ("page_short", "count_mismatch") and e["last_good"]["count"] == 6


# ------------------------------------------------------------------ both

@pytest.mark.parametrize("build", [lambda: tx()[0], lambda: wa()[0]])
def test_every_record_has_every_required_key_and_passes_the_shared_check(build):
    for r in build().values():
        assert [k for k in schema.KEYS if k in r] == list(r)
        schema.check_operation(r)


MACHINE = re.compile(r"\bMac\b|\brunner\b|\bproxy\b|http_fallback|\bmachine\b|\blaptop\b|developer|\bhelper\b|"
                     r"connection (?:is )?reset|\breview|\baudit|\bdecision|\bbrief\b|\bsession\b|\bagent\b",
                     re.IGNORECASE)


@pytest.mark.parametrize("name,sid", [("tx_tceq_cafo", "tx-tceq-cafo"), ("wa_wsda_dairies", "wa-wsda-dairies")])
def test_the_readers_and_their_source_files_state_the_services_behaviour_only(name, sid):
    pipeline = Path(__file__).resolve().parents[1]
    for path in (pipeline / "operations" / f"{name}.py", SOURCES / f"{sid}.yaml"):
        text = path.read_text().replace("machine_readable", "")
        assert not MACHINE.search(text), (path.name, MACHINE.search(text).group(0))


@pytest.mark.parametrize("sid", ["tx-tceq-cafo", "wa-wsda-dairies"])
def test_the_source_files_name_no_record_link_and_no_code_in_words_without_its_definition(sid):
    reg = registry(sid)
    assert reg["id"] == sid and reg["role"] == "permits" and reg["cadence"] == "weekly"
    text = (SOURCES / f"{sid}.yaml").read_text()
    assert "Record link: none" in text


def test_the_fixtures_hold_invented_values_only():
    for path in (FIX / "tx-cafo-general.csv", FIX / "tx-cafo-individual.csv", FIX / "wa-dairies-rows.json"):
        text = path.read_text()
        names = re.findall(r"EXAMPLE[A-Z ]*|Example[A-Za-z ]*", text)
        assert names
        assert "@" not in text
