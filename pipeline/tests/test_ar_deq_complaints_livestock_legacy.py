"""Arkansas DEQ's older complaint search (ingest/ar_deq_complaints_livestock_legacy.py). fixtures/
ar_deq_complaints_livestock_legacy/manure_2010.html is a real answer of adeq.state.ar.us (2026-12-23) to the form for
"manure" in 2010 (six complaints), and detail_031229.html a real detail page; in both every person's name is replaced
by an invented one and every telephone number by a 555 number. rows.json holds the complaints of 2023 and 2024 the
farm words find (the rows the reader parses from the real pages), with the same replacements.
Run from pipeline/: python -m pytest tests/test_ar_deq_complaints_livestock_legacy.py -q
"""
from __future__ import annotations

import copy
import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import ar_deq_complaints_livestock as SEEK  # noqa: E402
from ingest import ar_deq_complaints_livestock_legacy as L  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ar_deq_complaints_livestock_legacy"
AT = "2026-12-23T18:00:00Z"
Y2010 = (date(2010, 1, 1), date(2010, 12, 31))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(L, "http_post", refuse)
    monkeypatch.setattr(L, "http_get", refuse)
    monkeypatch.setattr(L.time, "sleep", lambda s: None)


def page() -> str:
    return (FIX / "manure_2010.html").read_text(encoding="utf-8")


def detail_page() -> str:
    return (FIX / "detail_031229.html").read_text(encoding="utf-8")


def rows_2023_2024() -> list[dict]:
    return json.loads((FIX / "rows.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- the page

def test_a_result_page_gives_each_complaint_and_its_three_texts():
    found, rows = L.check_page(page(), "manure", *Y2010)
    assert found == 6 and [r["number"] for r in rows] == ["010477", "011613", "010170", "010511", "010264", "011334"]
    r = {x["number"]: x for x in rows}
    assert [x["media"] for x in rows] == ["W", "W", "S", "W", "WN", "S"]
    assert r["010511"]["name"] == "Jo Rancher" and r["010511"]["address_lines"][-1] == "Eureka Springs"
    assert r["010511"]["county"] and r["010511"]["day"].startswith("2010-")
    assert r["010511"]["description"].startswith("The complaint stated that the ranch owners")
    assert r["010511"]["investigation"].startswith("An on site investigation was performed on 04/08/10.")
    assert r["010477"]["name"] == "UNKNOWN (BENTON COUNTY)" and r["010477"]["location"] is None
    assert r["011334"]["last_modified"].count("Last modified by") == 2
    assert "Last modified" not in r["011334"]["investigation"]
    assert all(x["kind"] == "C" for x in rows)


@pytest.mark.parametrize("word,start,end", [("litter", *Y2010), ("manure", date(2010, 1, 1), date(2010, 6, 30))])
def test_a_page_that_does_not_echo_the_query_fails(word, start, end):
    with pytest.raises(L.SearchFailed, match="does not echo"):
        L.check_page(page(), word, start, end)


def test_a_page_with_no_complaint_is_zero_only_with_the_no_records_line():
    p = page()
    i, j = p.index("Recs Found"), p.index("</tbody>")
    empty = p[:p.rfind("<", 0, i)] + L.NO_RECORDS + p[j + len("</tbody>"):]
    empty = L._TR.sub("", empty)
    assert L.check_page(empty, "manure", *Y2010) == (0, [])
    with pytest.raises(L.SearchFailed, match="neither a count"):
        L.check_page(empty.replace(L.NO_RECORDS, ""), "manure", *Y2010)


def test_a_page_cut_short_or_missing_a_number_fails():
    p = page()
    with pytest.raises(L.SearchFailed, match="not closed"):
        L.check_page(p[:p.index("</tbody>")], "manure", *Y2010)
    with pytest.raises(L.SearchFailed, match="without its number"):
        L.check_page(p.replace("CompInspNbr=010477\"", "CompInspNbr=x\"", 1), "manure", *Y2010)


class FakeNet:
    def __init__(self, answers):
        self.answers, self.asked, self.made, self.pages = answers, [], 0, None

    def search(self, word, start, end):
        self.asked.append((word, start, end))
        self.made += 1
        got = self.answers(word, start, end)
        if isinstance(got, Exception):
            raise got
        return got

    def detail(self, number):
        self.made += 1
        return detail_page().replace("031229", number)


def empty_page(word: str, start: date, end: date) -> str:
    p = page()
    i, j = p.index("Recs Found"), p.index("</tbody>")
    return with_echo(L._TR.sub("", p[:p.rfind("<", 0, i)] + L.NO_RECORDS + p[j + len("</tbody>"):]), word, start, end)


def only_rows(p: str, numbers: list[str]) -> str:
    """The page with only the complaints numbered, its count set to match."""
    out = L._TR.sub(lambda m: m.group(0) if any(f"CompInspNbr={n}\"" in m.group(1) for n in numbers) else "", p)
    return re.sub(r"Recs Found</abbr>:&nbsp;\d+", f"Recs Found</abbr>:&nbsp;{len(numbers)}", out)


def with_echo(p: str, word: str, start: date, end: date) -> str:
    return (p.replace("value='manure'", f"value='{word}'").replace('value="01/01/2010"', f'value="{start:%m/%d/%Y}"')
            .replace('value="12/31/2010"', f'value="{end:%m/%d/%Y}"'))


def test_rows_fewer_than_the_count_fail_and_a_count_past_a_page_is_asked_in_halves(monkeypatch):
    p = page()
    with pytest.raises(L.SearchFailed, match="the page says 7"):
        L.query(FakeNet(lambda w, a, b: p.replace("Recs Found</abbr>:&nbsp;6", "Recs Found</abbr>:&nbsp;7")),
                "manure", *Y2010)
    monkeypatch.setattr(L, "PAGE", 5)
    _, rows = L.check_page(p, "manure", *Y2010)
    nums = [r["number"] for r in rows]
    mid = date(2010, 7, 2)
    first = [r["number"] for r in rows if date.fromisoformat(r["day"]) <= mid]

    def answers(total):
        seen = []

        def answer(w, a, b, *page_no):
            seen.append((a, b))
            if (a, b) == Y2010:
                return re.sub(r"Recs Found</abbr>:&nbsp;\d+", f"Recs Found</abbr>:&nbsp;{total}",
                              only_rows(p, nums[:5]))
            keep = first if b == mid else [n for n in nums if n not in first]
            return only_rows(with_echo(p, w, a, b), keep)
        return answer, seen
    answer, seen = answers(6)
    got = L.query(FakeNet(answer), "manure", *Y2010)
    assert sorted(r["number"] for r in got) == sorted(nums)
    assert seen[1:] == [(date(2010, 1, 1), mid), (date(2010, 7, 3), date(2010, 12, 31))]
    answer, _ = answers(7)
    with pytest.raises(L.SearchFailed, match="the page says 7"):
        L.query(FakeNet(answer), "manure", *Y2010)


# ---------------------------------------------------------------- the selection, imported from the SEEK reader

def test_the_selection_is_the_seek_readers_rule_imported():
    assert L.SEEK is SEEK and "def description_reason" not in Path(L.__file__).read_text()
    r = {"kind": "C", "media": "W", "description": "Turkey litter drains down the gully into Bull Shoals Lake."}
    assert L.selection(r) is None
    assert L.selection({**r, "media": "A"}) == "not a water complaint"
    assert L.selection({**r, "kind": "I"}) == "not a complaint"
    for code in L.WATER_CODES:
        assert L.selection({**r, "media": code}) is None and code in L.MEDIA_CODES
    assert L.selection({**r, "description": "Odor from the chicken litter spread on fields."}) == "odour or dust alone"


def test_the_2010_page_keeps_the_complaints_of_manure_at_a_water():
    _, rows = L.check_page(page(), "manure", *Y2010)
    got = {r["number"]: L.selection(r) for r in rows}
    assert got["010264"] is None                     # manure flows into a ditch, a branch and the creek
    assert got["010511"] is None                     # horse manure piles in close proximity to the creek
    assert got["010170"] == "not a water complaint"  # media S
    assert got["011613"] == "no farm word"            # a dog breeder's pens near Beaver Lake


@pytest.mark.parametrize("row", rows_2023_2024(), ids=lambda r: r["number"])
def test_each_2023_and_2024_water_complaint_gets_its_rule_answer(row):
    assert L.selection(row) == row["_expected"]


# ---------------------------------------------------------------- the division's investigation text

@pytest.mark.parametrize("text,answer", [
    ("On May 3, 2023, I investigated. Manure from the barn entered Bear Creek.", "yes"),
    ("The complainant stated that manure flowed into Bear Creek.", "not stated"),
    ("Caller reports chicken litter washing into Mill Creek.", "not stated"),
    ("They indicated that the lagoon overflowed into Bear Creek.", "not stated"),
    ("According to the complainant, manure entered Bear Creek.", "not stated"),
    ("Alleged chicken litter run-off in Caney Creek resulted in dead fish.", "not stated"),
    ("No evidence found.", "not stated"),
    ("No manure reached any surface water.", "no"),
    ("The complainant stated manure entered the creek. Manure entered Bear Creek below the pasture.", "yes"),
    ("The complainant reported the following:\nManure entered Bear Creek.", "not stated"),
    ("The complainant reported the following:\nNo manure reached any surface water.", "not stated"),
    ("The complainant reported the following:\nIt rained.\n\nManure entered Bear Creek.", "yes"),
    ("Manure entered Bear Creek. No evidence of a fish kill was found.", "yes"),
    ("On May 3, manure entered Bear Creek.", "yes"),
    ("Manure entered Bear Creek, but not Mill Creek.", "yes"),
    ("Manure may have entered Bear Creek.", "not stated"),
    ("There was no evidence the litter had reached the ditch and entered Bear Creek.", "not stated"),
])
def test_the_division_s_own_sentences_decide_the_water_answer(text, answer):
    assert L.water_answer(text)["answer"] == answer


def saved(row: dict, **kw) -> dict:
    return {"row": row, "first_seen_at": AT, "last_seen_at": AT, **kw}


def kept_row(**kw) -> dict:
    _, rows = L.check_page(page(), "manure", *Y2010)
    r = copy.deepcopy({x["number"]: x for x in rows}["010264"])
    r.update(kw)
    return r


def test_a_complaint_and_an_agency_record():
    r, why = L.record("010264", saved(kept_row()), AT)
    assert why is None and r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    assert r["source_url"] == "https://adeq.state.ar.us/complaints/searches/p_complaints.aspx?CompInspNbr=010264"
    assert r["raw"]["complainant_description"] == kept_row()["description"]
    assert r["raw"]["description_label"] == L.DESCRIPTION_LABEL and r["started_at"] is None and r["ended_at"] is None
    a, _ = L.record("010264", saved(kept_row(investigation="On May 3 I visited the site. Manure from the pen "
                                                          "entered Cave Creek.")), AT)
    assert a["farm"]["record_kind"] == "agency_record" and a["farm"]["water_reached"] == "yes"
    assert "Manure from the pen entered Cave Creek" in a["farm"]["water_reached_words"]
    assert a["raw"]["reached_water"] is True and a["waterbody_text"] == "Cave Creek"
    c, _ = L.record("010264", saved(kept_row(investigation="The complainant stated that manure entered Cave Creek.")),
                    AT)
    assert c["farm"]["record_kind"] == "complaint" and c["raw"]["investigation_retold"]


def test_the_day_is_read_at_arkansas_offset_with_day_precision():
    r, _ = L.record("010264", saved(kept_row(day="2010-07-01")), AT)
    assert r["reported_at"] == "2010-07-01T00:00:00-05:00" and r["time_precision"] == "day"
    r, _ = L.record("010264", saved(kept_row(day="2010-01-15")), AT)
    assert r["reported_at"] == "2010-01-15T00:00:00-06:00"


def test_the_detail_page_and_its_point():
    d = L.parse_detail(detail_page(), "031229")
    assert d["Discharge To Stream Name"] == "Caney Creek" and d["Latitude"] is None and d["Media"] == "W - Water"
    assert d["Final Disposition Description"] == "Referred to other Agency"
    with pytest.raises(L.SearchFailed, match="does not name"):
        L.parse_detail(detail_page(), "031230")
    assert L.point({"Latitude": "35.65034", "Longitude": "-92.85606"}) == (35.65034, -92.85606)
    assert L.point({"Latitude": "35.65", "Longitude": "92.85"}) == (None, None)
    assert L.point({"Latitude": "45.0", "Longitude": "-92.8"}) == (None, None)
    r, _ = L.record("010264", saved(kept_row(), detail={"fields": {"Latitude": "35.6", "Longitude": "-92.8"}}), AT)
    assert (r["lat"], r["lon"], r["coord_source"]) == (35.6, -92.8, "source") and r["raw"]["coord_note"]


# ---------------------------------------------------------------- the state and the runs

def test_a_short_re_read_fails_and_a_complaint_gone_from_every_query_is_kept():
    state = {}
    _, rows = L.check_page(page(), "manure", *Y2010)
    L.fold_query(state, "manure", 2010, rows, AT)
    with pytest.raises(L.SearchFailed, match="short answer"):
        L.fold_query(state, "manure", 2010, rows[:4], "2026-12-24T18:00:00Z")
    L.fold_query(state, "manure", 2010, rows[:6], "2026-12-24T18:00:00Z")
    rows2 = [r for r in rows if r["number"] != "011334"]
    state["queries"]["manure:2010"]["found"] = 5
    L.fold_query(state, "manure", 2010, rows2, "2026-12-25T18:00:00Z")
    assert state["complaints"]["011334"]["gone_at"] == "2026-12-25T18:00:00Z"
    L.fold_query(state, "horse", 2010, rows, "2026-12-26T18:00:00Z")
    assert "gone_at" not in state["complaints"]["011334"]


def test_a_field_given_empty_keeps_the_saved_value():
    state = {}
    _, rows = L.check_page(page(), "manure", *Y2010)
    L.fold_query(state, "manure", 2010, rows, AT)
    cut = copy.deepcopy(rows)
    cut[3]["investigation"] = None
    L.fold_query(state, "manure", 2010, cut, "2026-12-24T18:00:00Z")
    c = state["complaints"][cut[3]["number"]]
    assert c["row"]["investigation"] == rows[3]["investigation"] and c["kept_fields"] == {"investigation": "2026-12-23"}


def test_the_order_reads_the_history_newest_first_then_one_year_a_run():
    assert L.order({})[:2] == [("manure", 2024), ("manuer", 2024)] and len(L.order({})) == 17 * 25
    state = {"queries": {f"{w}:{y}": {"read_at": f"2026-12-{10 + (y % 10):02d}T00:00:00Z", "found": 0}
                         for w in L.WORDS for y in range(2000, 2025)}}
    nxt = L.order(state)
    # 2000, 2010 and 2020 were read longest ago; of those the newest year goes first
    assert len(nxt) == 17 and {y for _, y in nxt} == {2020}


def test_a_run_stops_at_its_time_limit_and_the_next_run_goes_on(monkeypatch):
    clock = iter(range(0, 100000, 200))
    monkeypatch.setattr(L.time, "monotonic", lambda: next(clock))

    def answers(w, a, b):
        return with_echo(page(), w, a, b) if (w, a.year) == ("manure", 2010) else empty_page(w, a, b)
    state, errors = {}, []
    net = FakeNet(answers)
    c = L.run(state, net, AT, errors)
    assert c["stopped_at_time_limit"] and c["queries_read"] == 3 and len(state["queries"]) == 3
    net2 = FakeNet(answers)
    L.run(state, net2, "2026-12-24T18:00:00Z", errors)
    assert (net2.asked[0][0], net2.asked[0][1].year) == L.order({})[3] and len(state["queries"]) == 6


def test_a_failed_query_is_asked_again_and_keeps_the_feed_unhealthy(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "WORDS", ("manure",))
    monkeypatch.setattr(L, "FIRST_YEAR", 2010)
    monkeypatch.setattr(L, "LAST_DAY", date(2010, 12, 31))
    (tmp_path / "pages").mkdir()
    rc = L.main(["--at", AT, "--state", str(tmp_path / "s.json"), "--out", str(tmp_path / "o.json"),
                 "--pages", str(tmp_path / "pages")])
    d = json.loads((tmp_path / "o.json").read_text())
    assert rc == 1 and d["ok"] is False and d["records"] == []
    (tmp_path / "pages" / "manure_2010.html").write_text(page())
    for n in ("010264", "010511"):
        (tmp_path / "pages" / f"detail_{n}.html").write_text(detail_page().replace("031229", n))
    rc = L.main(["--at", AT, "--state", str(tmp_path / "s.json"), "--out", str(tmp_path / "o.json"),
                 "--pages", str(tmp_path / "pages")])
    d = json.loads((tmp_path / "o.json").read_text())
    assert rc == 0 and d["ok"] is True and [r["source_record_id"] for r in d["records"]] == ["010511", "010264"]
    assert d["meta"]["history_read"] is True and d["meta"]["details_read"] == 2
    assert d["records"][0]["raw"]["detail"]["Media"] == "W - Water"


def test_a_refusal_or_an_answer_past_the_limit_fails_the_query(monkeypatch):
    class R:
        def __init__(self, status=200, body=b"", headers=None):
            self.status_code, self.body, self.headers, self.is_redirect = status, body, headers or {}, False

        def raise_for_status(self):
            if self.status_code >= 400:
                import requests
                raise requests.HTTPError(f"HTTP {self.status_code}")

        def iter_content(self, n):
            for i in range(0, len(self.body), n):
                yield self.body[i:i + n]

        def close(self):
            pass
    calls = []
    monkeypatch.setattr(L, "http_post", lambda s, url, **kw: calls.append(kw) or R(403))
    net = L.Net(object())
    import requests
    with pytest.raises(requests.HTTPError):
        net.search("manure", *Y2010)
    assert len(calls) == 1 and calls[0]["stream"] is True and calls[0]["allow_redirects"] is False
    monkeypatch.setattr(L, "http_post", lambda s, url, **kw: R(200, b"x" * (L.MAX_BYTES + 10)))
    with pytest.raises(L.SearchFailed, match="passed"):
        net.search("manure", *Y2010)


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_the_law_entry_and_the_register_row_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    src = (root / "data" / "sources" / f"{L.SOURCE_ID}.yaml").read_text()
    assert f'id: "{L.SOURCE_ID}"' in src and 'event_types: ["farm_release"]' in src
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert L.SOURCE_ID in law["AR"]["read_by_site"]
    reg = json.loads((root / "data" / "notice-channels" / "ar.json").read_text())
    rows_ = reg["channels"] if isinstance(reg, dict) else reg
    row = next(r for r in rows_ if r["id"] == "ar-deq-legacy-complaints")
    assert row["feed_source_id"] == L.SOURCE_ID and row["unmonitored_reason"] == "feed_ingested"
    assert "ar_deq_complaints_livestock_legacy" in (root / "Makefile").read_text()


def test_a_detail_page_without_its_fields_fails_and_keeps_the_saved():
    with pytest.raises(L.SearchFailed, match="lacks"):
        L.parse_detail("<html><body>Details for Complaint Number 010264</body></html>", "010264")
    qs = {f"{w}:{y}": {"read_at": AT, "found": 0} for w in L.WORDS for y in range(2000, 2025)}
    state = {"complaints": {"010264": {"row": kept_row(), "detail": {"read_at": AT, "fields": {"Latitude": "35.6"}},
                                       "changed_at": "2026-12-24T00:00:00Z"}},
             "queries": qs, "rotation_at": "2026-12-24T17:00:00Z"}

    class Bad(FakeNet):
        def detail(self, number):
            return "<html><body>Details for Complaint Number 010264</body></html>"
    errors = []
    L.run(state, Bad(None), "2026-12-24T18:00:00Z", errors)
    assert errors and "lacks" in errors[0]
    assert state["complaints"]["010264"]["detail"]["fields"] == {"Latitude": "35.6"}


def test_a_cut_text_and_an_emptied_field_keep_the_saved_values():
    state = {}
    _, rows = L.check_page(page(), "manure", *Y2010)
    L.fold_query(state, "manure", 2010, rows, AT)
    cut = copy.deepcopy(rows)
    cut[3]["investigation"] = rows[3]["investigation"][:40]
    cut[3]["afin"], cut[3]["address_lines"] = None, []
    L.fold_query(state, "manure", 2010, cut, "2026-12-24T18:00:00Z")
    c = state["complaints"][rows[3]["number"]]
    assert c["row"]["investigation"] == rows[3]["investigation"] and c["row"]["afin"] == rows[3]["afin"]
    assert c["row"]["address_lines"] == rows[3]["address_lines"]
    assert set(c["kept_fields"]) == {"investigation", "afin", "address_lines"}


@pytest.mark.parametrize("change,word", [
    (lambda p: p.replace('headers="AFIN"', 'headers="Facility"'), "without its AFIN cell"),
    (lambda p: p.replace("02/10/2010", "02/30/2010"), "no calendar day"),
    (lambda p: p.replace("02/10/2010", "02/10/2025"), "outside the days asked"),
    (lambda p: p.replace("CompInspNbr=010264\"", "CompInspNbr=010477\"").replace(">010264<", ">010477<"),
     "listed twice"),
])
def test_a_changed_or_faulty_page_fails(change, word):
    p = change(page())
    assert p != page()
    with pytest.raises(L.SearchFailed, match=word):
        L.check_page(p, "manure", *Y2010)


def test_a_single_day_with_more_than_a_page_is_read_page_by_page(monkeypatch):
    monkeypatch.setattr(L, "PAGE", 4)
    _, rows = L.check_page(page(), "manure", *Y2010)
    day = date(2010, 2, 10)
    nums = [r["number"] for r in rows]
    pages = []

    def answer(w, a, b, page_no=1):
        pages.append(page_no)
        keep = nums[:4] if page_no == 1 else nums[4:]
        q = only_rows(with_echo(page(), w, a, b), keep)
        q = re.sub(r"\d{2}/\d{2}/2010(?=&nbsp;)", "02/10/2010", q)
        return re.sub(r"Recs Found</abbr>:&nbsp;\d+", "Recs Found</abbr>:&nbsp;6", q)

    class N(FakeNet):
        def search(self, word, start, end, page_no=1):
            self.made += 1
            return answer(word, start, end, page_no)
    got = L.query(N(None), "manure", day, day)
    assert pages == [1, 2] and sorted(r["number"] for r in got) == sorted(nums)


def test_no_request_is_sent_after_the_time_limit(monkeypatch):
    clock = iter([2000, 2000, 2000])
    monkeypatch.setattr(L.time, "monotonic", lambda: next(clock))
    net = FakeNet(lambda *a: page())
    with pytest.raises(L.TimeUp):
        L.query(net, "manure", *Y2010, deadline=1500)
    assert net.made == 0


def test_once_the_history_is_read_a_year_is_read_once_a_day_and_a_failed_query_first():
    qs = {f"{w}:{y}": {"read_at": "2026-12-01T00:00:00Z", "found": 0} for w in L.WORDS for y in range(2000, 2025)}
    state = {"queries": qs, "rotation_at": "2026-12-24T10:00:00Z"}
    assert L.order(state, "2026-12-24T18:00:00Z") == []
    assert len(L.order(state, "2026-12-25T07:00:00Z")) == 17
    state["query_failures"] = {"hog:2015": {"at": "x", "reason": "y"}}
    assert L.order(state, "2026-12-24T18:00:00Z")[0] == ("hog", 2015)


def test_the_street_is_the_line_before_the_city_and_the_county_is_kept_as_written():
    _, rows = L.check_page(page(), "manure", *Y2010)
    r = {x["number"]: x for x in rows}["010511"]
    rec, _ = L.record("010511", saved(r), AT)
    assert rec["raw"]["street"] == "777 Hidden Valley Ranch Road" and rec["raw"]["city"] == "Eureka Springs"
    assert rec["raw"]["county_as_written"] == r["county"] and rec["raw"]["county"] == f"{r['county']} County"


def test_each_query_is_saved_as_it_is_read(tmp_path, monkeypatch):
    saved_states = []
    state = {}
    L.run(state, FakeNet(lambda w, a, b: with_echo(page(), w, a, b) if (w, a.year) == ("manure", 2010)
                         else empty_page(w, a, b)), AT, [], checkpoint=lambda st: saved_states.append(len(st["queries"])))
    assert saved_states[:3] == [1, 2, 3]


# ---------------------------------------------------------------- the coded Discharge To Stream

def detail(flag: str | None, name: str | None = None) -> dict:
    return {"fields": {"Discharge To Stream": flag, "Discharge To Stream Name": name, "Latitude": None,
                       "Longitude": None}}


@pytest.mark.parametrize("investigation,flag,kind", [
    # the flag beside the division's own words that staff saw, found or photographed a discharge: the division's record
    ("I inspected on November 17. I photographed two unpermitted discharges. A discharge from the east side of the "
     "dairy lagoon where the levee was topped.", "Y", "agency_record"),
    ("We observed manure discharging from the barn into the ravine.", "Y", "agency_record"),
    # a finding that names no livestock waste, the flag beside it: no finding of waste reaching a stream
    ("I inspected on November 17. I photographed two unpermitted discharges. Please see separate inspection report.",
     "Y", "complaint"),
    ("A waste water pipe was observed discharging down a hill side.", "Y", "complaint"),
    ("Sediment was observed running off the construction pad into the ditch.", "Y", "complaint"),
    ("Water was observed flowing in the ditch after the rain.", "Y", "complaint"),
    # the flag alone, or beside words of no discharge seen, is no finding
    ("I photographed two unpermitted discharges.", "N", "complaint"),
    ("I photographed two unpermitted discharges.", None, "complaint"),
    ("Two piles of horse manure were observed adjacent to Example Creek. No drainage was observed emanating from the "
     "piles. A waste water pipe was observed discharging down a hill side.", "Y", "complaint"),
    ("I observed a mixture of manure and hay stockpiled near the barn.", "Y", "complaint"),
    ("I observed water from the hog pen entering the drainage swale. I did not observe any flow in the swale.", "Y",
     "complaint"),
    ("See separate reconnaissance inspection form for details and photos.", "Y", "complaint"),
])
def test_the_stream_flag_beside_the_divisions_own_finding(investigation, flag, kind):
    r, _ = L.record("010264", saved(kept_row(investigation=investigation), detail=detail(flag, "Example Creek")), AT)
    assert r["farm"]["record_kind"] == kind
    assert r["farm"]["water_reached"] == ("yes" if kind == "agency_record" else "not stated")
    if kind == "agency_record":
        assert r["farm"]["water_reached_words"].startswith("Discharge To Stream: Y. ")
        assert r["raw"]["record_kind_basis"].startswith("the division's coded Discharge To Stream")
        assert r["waterbody_text"] == "Example Creek"
    else:
        assert r["waterbody_text"] is None


@pytest.mark.parametrize("name,water", [
    ("Example River", "Example River"),
    ("UT of Example Creek", "UT of Example Creek"),
    ("BRUSHY CREEK", "BRUSHY CREEK"),
    ("Unnamed tributary of Example Cr", None),       # cut at 30 characters
    ("UNNAMED DITCH", None),
    ("Road ditch drains to Example Lak", None),
    ("stormwater conveyance, thence", None),
    ("N/A", None),
    ("not observed at inspection tim", None),
    (None, None),
])
def test_the_stream_name_only_when_a_water_is_written_whole(name, water):
    assert L.stream_name({"Discharge To Stream Name": name}) == water


def test_a_numbered_lagoon_pond_is_no_water_denied():
    w = L.water_answer("Wastewater from Pond 1 was not flowing over the spillway into Pond 2, and level of Pond 2 was "
                       "well below the pumpdown mark.")
    assert w["answer"] == "not stated"
