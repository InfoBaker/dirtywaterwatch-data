"""New York DEC's bulk spill archive (ingest/ny_dec_spills_archive.py, run weekly by .github/workflows/ny-spills-archive.yml)
and what its extract gives the New York farm records (ingest/ny_dec_spills_farm.py, The spill archive).

fixtures/ny_dec_spills_archive/archive.json holds lines of allspills.txt and allmats.txt from DEC's spills.zip of
2026-12-25 for 18 farm spills and two others (a gasoline spill and a milk spill), with the facility, street, DEC lead
and spiller columns replaced or emptied and each person's name, farm name, street, telephone number and e-mail address
in the remarks replaced by invented ones; the tests build the zip from it (Windows-1252 text, CRLF lines, as served).
Run from pipeline/: python -m pytest tests/test_ny_dec_spills_archive.py -q
"""
from __future__ import annotations

import copy
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pytest
import requests
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import ia_dnr_focomp_spills as S  # noqa: E402
from ingest import ny_dec_spills_archive as X  # noqa: E402
from ingest import ny_dec_spills_farm as N  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).resolve().parent / "fixtures" / "ny_dec_spills_archive"
ROWS = Path(__file__).resolve().parent / "fixtures" / "ny_dec_spills_farm" / "rows.json"
AT = "2026-12-25T20:00:00Z"
LM = "Fri, 25 Dec 2026 11:34:36 GMT"
ETAG = '"1139f198-66373b565cb00"'
FARM = ["0370286", "0912073", "1104196", "1213910", "1807534", "2407631", "2503308", "2504881", "2600590", "2603924",
        "2301389", "2603097", "1800075", "1203366", "0651713", "2409839", "1306478", "1301681"]


def fixture() -> dict:
    return json.loads((FIX / "archive.json").read_text(encoding="utf-8"))


def zip_bytes(spills: list[str] | None = None, mats: list[str] | None = None, members: dict | None = None) -> bytes:
    """The archive as DEC serves it, built from the fixture (or the lines given): Windows-1252 text, CRLF lines."""
    import io
    d = fixture()
    sp = d["allspills.txt"] if spills is None else spills
    ma = d["allmats.txt"] if mats is None else mats
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in (members or {"allspills.txt": ("\r\n".join(sp) + "\r\n").encode("cp1252"),
                                       "allmats.txt": ("\r\n".join(ma) + "\r\n").encode("cp1252"),
                                       "allttf.txt": b""}).items():
            z.writestr(name, data)
    return buf.getvalue()


def write_zip(tmp: Path, **kw) -> Path:
    p = tmp / "spills.zip"
    p.write_bytes(zip_bytes(**kw))
    return p


STAMP = {"last_modified": LM, "length": 1, "etag": ETAG}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(X.requests, "get", refuse)
    monkeypatch.setattr(X.requests, "head", refuse)
    monkeypatch.setattr(X.time, "sleep", lambda s: None)
    monkeypatch.setattr(N, "http_get", refuse)


@pytest.fixture(scope="module")
def extract() -> dict:
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        return X.extract(write_zip(Path(t)), STAMP, None, AT)


# ---------------------------------------------------------------- the archive, read

def test_each_farm_spill_once_with_decs_columns_as_written_and_nothing_of_the_spiller(extract):
    assert sorted(extract["spills"]) == sorted(FARM)
    assert extract["counts"]["farm_spills"] == extract["counts"]["spills"] == 18
    assert extract["counts"]["two_or_more_lines"] == 2 and extract["counts"]["lines_disagree"] == []
    assert extract["counts"]["unreadable"] == [] and extract["counts"]["not_in_allspills"] == []
    e = extract["spills"]["2503308"]
    assert set(e) == set(X.KEPT) | {"materials"}
    assert e["ReportedBy"] == "Local Agency" and e["SpillDate"] == "2025-07-12 13:33:00"
    assert e["RcvdDate"] == "2025-07-12 13:59:00" and (e["Lattitude"], e["Longitude"]) == ("-78.907112462", "42.221052986")
    assert e["CallerRemark"].startswith("Running downhill in a ditch toward a pond -- unknown if impacted yet.")
    assert e["DECRemark"].endswith("The site is closed.")
    assert e["materials"] == [{"MaterialName": "manure", "MedSW": "False"}]       # MedSW as DEC wrote it
    assert extract["schema"] == N.ARCHIVE_SCHEMA and extract["source"] == N.ARCHIVE_URL and extract["read_at"] == AT
    assert extract["last_modified"] == LM and extract["etag"] == ETAG
    text = json.dumps(extract)
    assert "EXAMPLETOWN" not in text and "SpillerName" not in text and "contactPhone" not in text


def test_the_gasoline_and_the_milk_spill_are_left_out_by_the_readers_own_material_rule(extract):
    assert X.F is N and X.KEPT is N.ARCHIVE_KEPT
    d = fixture()
    assert set(d["decoys"]).isdisjoint(extract["spills"])
    milk = [ln.split("|") for ln in d["allmats.txt"][1:] if ln.split("|")[1].strip() == d["decoys"][1]]
    assert milk and all(N.material_class(c[6]) == "dairy" for c in milk)


def test_a_windows_1252_line_and_a_utf8_line_are_read_as_written(tmp_path, extract):
    assert extract["spills"]["2409839"]["CallerRemark"].startswith("From email: I’m sick of")
    assert X.text("café".encode("utf-8") + b"\r\n") == "café"
    assert X.text(b"it\x92s\r\n") == "it’s" and X.text(b"a\x81b") == "a�b"


def test_a_stray_quote_in_the_spillers_columns_keeps_the_line_and_a_csv_reader_would_merge_it(extract):
    import csv
    import io
    line = next(ln for ln in fixture()["allspills.txt"] if ln.startswith("2600590"))
    assert '"1 EXAMPLE RD|EXAMPLETOWN"' in line
    assert extract["spills"]["2600590"]["ReportedBy"] == "Local Agency"
    assert extract["spills"]["2600590"]["CallerRemark"].endswith("Sheriff's office is on scene.")
    assert len(next(csv.reader(io.StringIO(line), delimiter="|"))) != len(X.SPILLS_HEADER)


def test_a_pipe_inside_a_remark_and_an_empty_remark_split_by_position():
    line = next(ln for ln in fixture()["allspills.txt"] if ln.startswith("1306478"))
    piped = line.replace('"farm truck took turn', '"farm truck | took turn', 1)
    row = X.parse_line(piped)
    assert row["CallerRemark"].startswith("farm truck | took turn") and row["Longitude"] == "-75.322478055"
    empty = next(ln for ln in fixture()["allspills.txt"] if ln.startswith("2603097"))
    assert X.parse_line(empty)["CallerRemark"] == ""


def test_two_lines_that_agree_give_one_entry_and_two_that_differ_give_none(tmp_path):
    d = fixture()
    lines = list(d["allspills.txt"])
    i = next(i for i, ln in enumerate(lines) if ln.startswith("2407631"))
    lines[i] = lines[i].replace("Overturned Dump truck mva", "Overturned dump truck", 1)
    out = X.extract(write_zip(tmp_path, spills=lines), STAMP, None, AT)
    assert "2407631" not in out["spills"] and out["counts"]["lines_disagree"] == ["2407631"]
    assert "0651713" in out["spills"]


def _broken(line: str) -> str:
    return line.replace('"|', "|", 1)       # the caller's remark loses its closing quote


def test_an_unreadable_farm_line_is_counted_and_its_spill_left_out(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "UNREADABLE_SHARE", 0.1)     # 1 of 18 here; 38 of the 761 farm spills on 2026-12-25
    lines = [_broken(ln) if ln.startswith("1306478") else ln for ln in fixture()["allspills.txt"]]
    assert X.parse_line(next(ln for ln in lines if ln.startswith("1306478"))) is None
    out = X.extract(write_zip(tmp_path, spills=lines), STAMP, None, AT)
    assert out["counts"]["unreadable"] == ["1306478"] and "1306478" not in out["spills"]


def test_unreadable_farm_lines_over_their_share_fail_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "UNREADABLE_SHARE", 0.1)
    lines = [_broken(ln) if ln[:7] in FARM[:2] else ln for ln in fixture()["allspills.txt"]]
    with pytest.raises(X.ArchiveError, match="cannot be split"):
        X.extract(write_zip(tmp_path, spills=lines), STAMP, None, AT)


@pytest.mark.parametrize("change,word", [
    ("spills_header", "other columns"), ("mats_header", "other columns"), ("no_mats", "holds no allmats.txt"),
    ("damaged", "cannot be read as a zip"), ("too_large", "states more than"), ("no_farm", "names no farm spill"),
    ("long_line", "cannot be split")])
def test_a_changed_or_damaged_archive_fails_and_nothing_is_written(tmp_path, monkeypatch, change, word):
    d = fixture()
    kw = {}
    if change == "spills_header":
        kw["spills"] = [d["allspills.txt"][0].replace("|ReportedBy|", "|Reporter|")] + d["allspills.txt"][1:]
    elif change == "mats_header":
        kw["mats"] = [d["allmats.txt"][0] + "|Extra"] + d["allmats.txt"][1:]
    elif change == "no_mats":
        kw["members"] = {"allspills.txt": ("\r\n".join(d["allspills.txt"]) + "\r\n").encode("cp1252")}
    elif change == "too_large":
        monkeypatch.setitem(X.MAX_UNPACKED, "allspills.txt", 1000)
    elif change == "no_farm":
        kw["mats"] = [ln for ln in d["allmats.txt"] if N.material_class(ln.split("|")[6]) != "farm"]
    elif change == "long_line":
        monkeypatch.setattr(X, "MAX_LINE", 400)      # every farm line passes it but the shortest
    p = write_zip(tmp_path, **kw)
    if change == "damaged":
        b = p.read_bytes()
        p.write_bytes(b[:200] + bytes(x ^ 0xFF for x in b[200:400]) + b[400:])
    out = tmp_path / "out.json"
    rc = X.main(["--file", str(p), "--last-modified", LM, "--out", str(out)])
    assert rc == X.FAILED and not out.exists()
    with pytest.raises(X.ArchiveError, match=word):
        X.extract(p, STAMP, None, AT)


def test_an_extract_much_shorter_than_the_last_is_never_written_and_a_few_spills_short_is(tmp_path, extract):
    p = write_zip(tmp_path)
    last = copy.deepcopy(extract)
    last["spills"].update({f"99{i:05d}": last["spills"]["0912073"] for i in range(2)})       # 20 saved, 18 now
    assert X.extract(p, STAMP, last, AT)["counts"]["spills"] == 18
    last["spills"].update({f"98{i:05d}": last["spills"]["0912073"] for i in range(1)})       # 21 saved
    with pytest.raises(X.ArchiveError, match="a short archive"):
        X.extract(p, STAMP, last, AT)


def test_the_run_line_gives_counts_only_and_the_extract_is_written_whole(tmp_path, capsys):
    out = tmp_path / "out.json"
    rc = X.main(["--file", str(write_zip(tmp_path)), "--last-modified", LM, "--out", str(out)])
    line = capsys.readouterr().out
    assert rc == 0 and json.loads(out.read_text())["counts"]["spills"] == 18
    assert "18 farm spills, 18 kept" in line and "'Responsible Party': 5" in line
    for e in json.loads(out.read_text())["spills"].values():
        for k in ("CallerRemark", "DECRemark"):
            assert not e[k][:30] or e[k][:30] not in line
    assert not (tmp_path / "out.json.tmp").exists() and (tmp_path / "spills.zip").exists()     # --file is never removed


# ---------------------------------------------------------------- the network (HEAD, GET, resumes)

class Resp:
    def __init__(self, status=200, body=b"", headers=None, cut=None):
        self.status_code = status
        self.headers = headers or {}
        self.body, self.cut = body, cut
        self.is_redirect = status in (301, 302, 303, 307, 308)

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            if self.cut is not None and i >= self.cut:
                raise requests.exceptions.ChunkedEncodingError("connection broken")
            yield self.body[i:i + n]

    def close(self):
        pass


class Host:
    """DEC's host as the tests serve it: HEAD and GET of the archive, Range answers under If-Range."""

    def __init__(self, body: bytes, etag=ETAG, lm=LM, cuts=(), ctype="application/zip", head_status=200):
        self.body, self.etag, self.lm, self.cuts = body, etag, lm, list(cuts)
        self.ctype, self.head_status = ctype, head_status
        self.seen = []

    def headers(self, n):
        h = {"Content-Length": str(n), "Last-Modified": self.lm, "Content-Type": self.ctype}
        if self.etag:
            h["ETag"] = self.etag
        return h

    def head(self, url, **kw):
        self.seen.append(("HEAD", None))
        assert url == X.URL and kw.get("allow_redirects") is False
        return Resp(self.head_status, headers=self.headers(len(self.body)))

    def get(self, url, headers=None, **kw):
        assert url == X.URL and kw.get("allow_redirects") is False and kw.get("stream") is True
        rng = (headers or {}).get("Range")
        self.seen.append(("GET", rng, (headers or {}).get("If-Range")))
        cut = self.cuts.pop(0) if self.cuts else None
        if rng and (headers.get("If-Range") == self.etag):
            start = int(rng.split("=")[1].rstrip("-"))
            part = self.body[start:]
            h = {**self.headers(len(part)), "Content-Range": f"bytes {start}-{len(self.body) - 1}/{len(self.body)}"}
            return Resp(206, part, h, cut)
        return Resp(200, self.body, self.headers(len(self.body)), cut)


def run_net(tmp_path, host, previous=None, clock=None):
    out, work = tmp_path / "out.json", tmp_path / "work"
    argv = ["--out", str(out), "--work", str(work)]
    if previous is not None:
        (tmp_path / "prev.json").write_text(json.dumps(previous))
        argv += ["--previous", str(tmp_path / "prev.json")]
    rc = X.main(argv, get=host.get, head_fn=host.head, clock=clock)
    return rc, (json.loads(out.read_text()) if out.exists() else None), work


def test_an_unchanged_archive_makes_one_request_and_writes_nothing(tmp_path, extract):
    body = zip_bytes()
    prev = {**extract, "last_modified": LM, "length": len(body)}
    host = Host(body)
    rc, out, _ = run_net(tmp_path, host, prev)
    assert rc == X.UNCHANGED and out is None and host.seen == [("HEAD", None)]


def test_a_changed_archive_is_read_whole_in_one_get_written_once_and_removed(tmp_path, extract):
    body = zip_bytes()
    host = Host(body, lm="Sat, 26 Dec 2026 11:34:36 GMT")
    rc, out, work = run_net(tmp_path, host, {**extract, "length": len(body)})
    assert rc == 0 and host.seen == [("HEAD", None), ("GET", None, None)]
    assert out["last_modified"] == "Sat, 26 Dec 2026 11:34:36 GMT" and out["length"] == len(body)
    assert out["etag"] == ETAG and out["counts"]["spills"] == 18
    assert not (work / "spills.zip").exists()


def test_a_body_that_breaks_off_is_asked_again_from_where_it_stopped_under_the_strong_etag(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "CHUNK", 1024)
    host = Host(zip_bytes(), cuts=[3 * 1024])
    rc, out, _ = run_net(tmp_path, host)
    assert rc == 0, host.seen
    assert host.seen == [("HEAD", None), ("GET", None, None), ("GET", f"bytes={3 * 1024}-", ETAG)]
    assert out["counts"]["spills"] == 18 and out["length"] == len(host.body)


def test_a_resume_answered_200_reads_the_newer_archive_from_its_start(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "CHUNK", 1024)
    body = zip_bytes()
    host = Host(body, cuts=[4096])
    real = host.get

    def get(url, headers=None, **kw):
        if headers and headers.get("Range"):
            host.etag = '"newer"'               # the archive was rebuilt: If-Range no longer matches, 200 whole
        return real(url, headers=headers, **kw)
    rc = X.main(["--out", str(tmp_path / "o.json"), "--work", str(tmp_path / "w")], get=get, head_fn=host.head)
    assert rc == 0 and len(host.seen) == 3
    assert json.loads((tmp_path / "o.json").read_text())["etag"] == '"newer"'


@pytest.mark.parametrize("etag", [None, 'W/"weak"'])
def test_without_a_strong_etag_a_broken_body_fails(tmp_path, monkeypatch, etag):
    monkeypatch.setattr(X, "CHUNK", 1024)
    host = Host(zip_bytes(), etag=etag, cuts=[4096])
    rc, out, work = run_net(tmp_path, host)
    assert rc == X.FAILED and out is None and not (work / "spills.zip").exists()
    assert len(host.seen) == 2


def test_the_resumes_are_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "CHUNK", 1024)
    host = Host(zip_bytes(), cuts=[0] * 50)
    rc, out, _ = run_net(tmp_path, host)
    assert rc == X.FAILED and out is None and len(host.seen) <= X.MAX_REQUESTS


@pytest.mark.parametrize("status,ctype,word", [(403, "text/html", "HTTP 403"), (302, "text/html", "redirect"),
                                               (200, "text/html; charset=UTF-8", "a page"), (503, "", "HTTP 503")])
def test_a_refusal_a_redirect_or_a_page_fails_and_nothing_is_written(tmp_path, capsys, status, ctype, word):
    host = Host(zip_bytes(), ctype=ctype, head_status=status)
    rc, out, _ = run_net(tmp_path, host)
    line = capsys.readouterr().out
    assert rc == X.FAILED and out is None and word in line and host.seen == [("HEAD", None)]


def test_an_archive_over_the_bound_or_longer_than_stated_fails(tmp_path, monkeypatch):
    body = zip_bytes()
    monkeypatch.setattr(X, "MAX_BYTES", len(body) - 1)
    rc, out, _ = run_net(tmp_path, Host(body))
    assert rc == X.FAILED and out is None
    monkeypatch.setattr(X, "MAX_BYTES", 10 ** 9)
    host = Host(body)
    real = host.get
    host.get = lambda url, **kw: (lambda r: (setattr(r, "body", r.body + b"x") or r))(real(url, **kw))
    rc, out, _ = run_net(tmp_path, host)
    assert rc == X.FAILED and out is None


def test_the_run_limit_stops_the_download_and_is_under_the_workflows_timeout(tmp_path):
    class Late(X.Clock):
        def now(self):
            return X.WALL_S + 1
    rc, out, _ = run_net(tmp_path, Host(zip_bytes()), clock=Late())
    assert rc == X.FAILED and out is None
    wf = yaml.safe_load((ROOT / ".github/workflows/ny-spills-archive.yml").read_text())
    assert X.WALL_S + 10 * 60 <= wf["jobs"]["archive"]["timeout-minutes"] * 60
    assert X.MAX_BYTES > 3 * 289_010_072 and X.MAX_UNPACKED["allspills.txt"] > 5 * 696_368_251


def test_the_job_names_no_exception_text(tmp_path, capsys):
    host = Host(zip_bytes())

    def boom(url, **kw):
        raise requests.ConnectionError("SECRET-ANSWER-TEXT https://example.org/?token=abc")
    host.head = boom
    rc, _, _ = run_net(tmp_path, host)
    assert rc == X.FAILED and "SECRET-ANSWER-TEXT" not in capsys.readouterr().out


# ---------------------------------------------------------------- what the extract gives the records

def base_state() -> dict:
    state = {}
    N.fold(state, N.saved_answer(str(ROWS)), "2026-12-23T16:00:00Z")
    return state


def write_extract(tmp: Path, d: dict) -> Path:
    p = tmp / "extract.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


def records(state: dict) -> dict:
    return {r["source_record_id"]: r for r in N.records(state, AT)[0]}


@pytest.fixture()
def both(tmp_path, extract):
    st = base_state()
    before = records(st)
    assert N.take_archive(st, write_extract(tmp_path, extract)) == "taken: 18 spills"
    return before, records(st), st


def test_the_responsible_party_and_dec_make_a_complaint_decs_record_of_a_reported_spill(both):
    before, after, _ = both
    for n, rb in (("2504881", "Responsible Party"), ("1213910", "Responsible Party"), ("1807534", "DEC")):
        assert before[n]["farm"]["record_kind"] == "complaint"
        assert after[n]["farm"]["record_kind"] == "agency_record"
        assert after[n]["raw"]["record_kind_basis"] == f"Reported by (DEC's field): {rb}"
        assert after[n]["raw"]["archive"]["ReportedBy"] == rb


def test_who_reported_says_nothing_about_a_water(both, monkeypatch):
    before, after, st = both
    for n in after:
        if (after[n]["farm"].get("water_reached_words") or "").startswith("DEC's remark"):
            continue                    # DEC's own words, below
        assert after[n]["farm"]["water_reached"] == before[n]["farm"]["water_reached"]
        assert after[n]["waterbody_text"] == before[n]["waterbody_text"]
        assert after[n]["farm"].get("water_reached_words") == before[n]["farm"].get("water_reached_words")
    monkeypatch.setattr(N, "DEC_REMARK_OWN", False)
    for n, r in records(st).items():
        assert r["farm"]["water_reached"] == before[n]["farm"]["water_reached"], n
        assert r["waterbody_text"] == before[n]["waterbody_text"]


def test_a_value_whose_meaning_is_not_plain_leaves_the_kind(both):
    before, after, _ = both
    for n in ("1800075", "1306478", "1301681", "2409839"):           # Citizen, Other
        assert after[n]["farm"]["record_kind"] == before[n]["farm"]["record_kind"] == "complaint", n
        assert after[n]["raw"]["record_kind_basis"] == before[n]["raw"]["record_kind_basis"]
    assert N.OFFICIAL_REPORTERS == ("Fire Department", "Police Department", "Health Department", "Local Agency",
                                    "Federal Government")
    for v in ("Other", "Citizen", "Affected Persons", "Tank Tester", "Missing Code in Old Data - Must be fixed"):
        assert v not in N.OFFICIAL_REPORTERS + N.AGENCY_REPORTERS


def test_an_official_in_decs_field_is_the_reporter_unless_the_remarks_pass_on_a_call(both):
    before, after, _ = both
    assert N.OFFICIAL_REPORTER_FIELD is True
    for n, rb in (("0370286", "Police Department"), ("2407631", "Local Agency"), ("2503308", "Local Agency"),
                  ("2600590", "Local Agency"), ("2603097", "Fire Department"), ("2603924", "Local Agency")):
        assert before[n]["farm"]["record_kind"] == "complaint"
        assert after[n]["farm"]["record_kind"] == "agency_record", n
        assert after[n]["raw"]["record_kind_basis"] == f"Reported by (DEC's field): {rb}"
        assert "record_kind_relay" not in after[n]["raw"]
    r = after["2301389"]                # a town official passing on the complaints made to the town
    assert r["farm"]["record_kind"] == "complaint" and r["raw"]["record_kind_basis"].startswith("DEC's waterbody")
    assert r["raw"]["record_kind_relay"] == ("Reported by (DEC's field): Local Agency. The remarks pass on another "
                                             "person's call: \"COMPLAINT WAS CALLED\". Listed as a complaint.")


def test_an_official_who_passes_on_a_citizens_call_leaves_a_complaint(both):
    _, _, st = both
    e = st["archive"]["spills"]["2600590"]
    e["CallerRemark"] = "Deputy Example reported that a citizen called about manure flowing into the ditch."
    r = records(st)["2600590"]
    assert r["farm"]["record_kind"] == "complaint" and "\"citizen called\"" in r["raw"]["record_kind_relay"]
    e["CallerRemark"] = "No citizen called. Deputy Example reported manure on the road."      # a negated call
    assert records(st)["2600590"]["farm"]["record_kind"] == "agency_record"


def test_an_officials_report_counts_only_where_the_shared_rules_read_one_with_the_field_rule_off(both, monkeypatch):
    _, after, st = both
    monkeypatch.setattr(N, "OFFICIAL_REPORTER_FIELD", False)
    monkeypatch.setattr(N, "DEC_REMARK_OWN", False)
    said = {"calls": []}

    def speaks(own, account, agency=()):
        said["calls"].append((own, account, agency))
        return said["answer"]
    monkeypatch.setattr(S, "who_speaks", speaks)
    said["answer"] = ("official", "Sheriff's office is on scene")
    r = records(st)["2600590"]
    assert r["farm"]["record_kind"] == "agency_record"
    assert r["raw"]["record_kind_basis"] == ("Reported by (DEC's field): Local Agency. The official's own report, in "
                                             "the remarks: \"Sheriff's office is on scene\"")
    e = st["archive"]["spills"]["2600590"]
    assert ([e["DECRemark"]], [e["CallerRemark"]], N.AGENCY_NAMES) in said["calls"]
    for answer in (("other", "complaint"), ("agency", "WE CAN CONFIRM"), ("party", "x"), (None, None)):
        said["answer"] = answer
        assert records(st)["2600590"]["farm"]["record_kind"] == "complaint", answer
    said["answer"] = ("official", "words")
    assert records(st)["1800075"]["farm"]["record_kind"] == "complaint"      # a citizen's report: the field decides


def test_the_shared_rules_official_case_on_a_real_report_and_with_the_case_off(both, monkeypatch):
    _, _, st = both
    monkeypatch.setattr(N, "OFFICIAL_REPORTER_FIELD", False)
    e = st["archive"]["spills"]["2600590"]
    e["CallerRemark"] = "Deputy Example observed liquid manure flowing from the tanker into the roadside ditch."
    r = records(st)["2600590"]
    assert r["farm"]["record_kind"] == "agency_record" and "Deputy Example observed" in r["raw"]["record_kind_basis"]
    monkeypatch.setattr(S, "OFFICIAL_CASE", False)
    assert records(st)["2600590"]["farm"]["record_kind"] == "complaint"
    e["CallerRemark"] = "Deputy Example reported that a citizen saw manure flowing into the ditch."
    monkeypatch.setattr(S, "OFFICIAL_CASE", True)
    assert records(st)["2600590"]["farm"]["record_kind"] == "complaint"      # another's account the official passes on


def test_a_finding_of_decs_staff_in_decs_remark_makes_decs_record_with_decs_water_answer(both, monkeypatch):
    before, _, st = both
    monkeypatch.setattr(N, "OFFICIAL_REPORTER_FIELD", False)      # 2603924's reporter, a local agency, aside
    assert N.DEC_REMARK_OWN is True
    r = records(st)["2603924"]
    assert before["2603924"]["farm"]["record_kind"] == "complaint"
    assert r["farm"]["record_kind"] == "agency_record"
    assert r["raw"]["record_kind_basis"] == ("DEC's remark (DECRemark, \"Remarks of DEC personnel.\") records what DEC's "
                                             "staff found: \"WE CAN CONFIRM MANURE HAS MADE IT TO THE GENESEE RIVER\"")
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "GENESEE RIVER"
    assert r["farm"]["water_reached_words"] == ("DEC's remark (DECRemark, \"Remarks of DEC personnel.\"): \"WE CAN "
                                                "CONFIRM MANURE HAS MADE IT TO THE GENESEE RIVER\"")
    assert r["raw"]["water_name_basis"] == "DEC's remark (DECRemark), read by the shared clause rules"
    # the caller's remark is the report as it came in: a finding there alone makes nothing
    e = st["archive"]["spills"]["1306478"]
    e["CallerRemark"], e["DECRemark"] = "Staff observed manure entering Bear Creek.", "Referred to DOW."
    assert records(st)["1306478"]["farm"]["record_kind"] == "complaint"
    e["DECRemark"] = "ECO Example observed manure entering Bear Creek."
    r = records(st)["1306478"]
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "yes"
    monkeypatch.setattr(N, "DEC_REMARK_OWN", False)
    for n in ("2603924", "1306478"):
        r = records(st)[n]
        assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated", n
        assert r["raw"]["record_kind_basis"] == before[n]["raw"]["record_kind_basis"]


def test_decs_remark_answers_the_water_of_decs_record_and_never_a_complaints(both, monkeypatch):
    _, after, st = both
    for n in ("2600590", "2407631"):    # DEC's records by their reporter; DEC: "No streams affected", "No ... water"
        assert after[n]["farm"]["water_reached"] == "no", n
        assert after[n]["farm"]["water_reached_words"].startswith("DEC's remark (DECRemark,")
    assert "No streams affected" in after["2600590"]["farm"]["water_reached_words"]
    e = st["archive"]["spills"]["1306478"]      # a complaint whose DEC remark denies a water: it stays not stated
    e["DECRemark"] = "No streams affected."
    r = records(st)["1306478"]
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    monkeypatch.setattr(N, "DEC_REMARK_OWN", False)
    for n in ("2600590", "2407631"):
        r = records(st)[n]
        assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "not stated"
        assert "water_reached_words" not in r["farm"]


def test_a_water_answer_read_by_hand_as_unsupported_stays_not_stated(both, monkeypatch):
    _, _, st = both
    monkeypatch.setitem(N.WATER_HELD, "2600590", "No streams affected")
    r = records(st)["2600590"]
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "not stated"
    assert r["raw"]["water_reached_held"] == ("DEC's remark (DECRemark): \"No streams affected\". The water reached is "
                                              "listed as not stated.")
    st["archive"]["spills"]["2600590"]["DECRemark"] = "No streams were affected."     # the words gone: read again
    assert records(st)["2600590"]["farm"]["water_reached"] == "no"


def test_an_agency_record_by_its_water_keeps_its_basis_whoever_reported_it(tmp_path, extract):
    rows = json.loads(ROWS.read_text())
    for a in rows["rows"]:
        if a["spill_number"] == "2504881":
            a["waterbody"] = "MILL CREEK"
    p = tmp_path / "rows.json"
    p.write_text(json.dumps(rows))
    st = {}
    N.fold(st, N.saved_answer(str(p)), AT)
    N.take_archive(st, write_extract(tmp_path, extract))
    r = records(st)["2504881"]
    assert r["farm"]["record_kind"] == "agency_record" and r["raw"]["record_kind_basis"].startswith("DEC's waterbody")
    assert r["raw"]["archive"]["ReportedBy"] == "Responsible Party" and r["waterbody_text"] == "MILL CREEK"


def held_state(tmp_path, extract, remark=None) -> dict:
    rows = json.loads(ROWS.read_text())
    a = copy.deepcopy(next(r for r in rows["rows"] if r["spill_number"] == "2504881"))
    a.update(spill_number="0651713", spill_date="2006-12-14T00:00:00.000", received_date="2006-12-14T00:00:00.000")
    st = {"spills": {"0651713": {"lines": [a], "first_seen_at": AT, "last_seen_at": AT}}}
    ex = copy.deepcopy(extract)
    if remark is not None:
        ex["spills"]["0651713"]["DECRemark"] = remark
    N.take_archive(st, write_extract(tmp_path, ex))
    return st


def test_the_held_spill_stays_a_complaint_while_decs_remark_holds_its_words(tmp_path, extract):
    r = records(held_state(tmp_path, extract))["0651713"]
    assert r["farm"]["record_kind"] == "complaint" and r["raw"]["archive"]["ReportedBy"] == "DEC"
    assert r["raw"]["record_kind_held"] == ("Reported by (DEC's field): DEC. DEC's remark: \"FOUND NO SPILT MANURE "
                                            "EITHER ON LAND OR IN THE TWO TRIBS HE CHECKED\". Listed as a complaint.")
    r = records(held_state(tmp_path, extract, remark="12/15/06 ECO EXAMPLE FOUND MANURE ON THE ROAD."))["0651713"]
    assert r["farm"]["record_kind"] == "agency_record" and "record_kind_held" not in r["raw"]


def test_a_held_spill_is_held_by_either_remark_and_for_each_rule(both, monkeypatch):
    _, _, st = both
    monkeypatch.setitem(N.HELD, "2600590", "Sheriff's office is on scene")      # in the caller's remark
    r = records(st)["2600590"]
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    assert r["raw"]["record_kind_held"] == ("Reported by (DEC's field): Local Agency. The caller's remark: \"Sheriff's "
                                            "office is on scene\". Listed as a complaint.")
    monkeypatch.setattr(N, "OFFICIAL_REPORTER_FIELD", False)
    monkeypatch.setitem(N.HELD, "2603924", "WE CAN CONFIRM")                     # a finding in DEC's remark
    r = records(st)["2603924"]
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    assert r["raw"]["record_kind_held"] == ("A finding of DEC's staff in DEC's remark (DECRemark). DEC's remark: \"WE "
                                            "CAN CONFIRM\". Listed as a complaint.")


def test_the_held_lists_are_spill_numbers_with_words():
    assert len(N.HELD) == 13 and len(N.WATER_HELD) == 1
    for d in (N.HELD, N.WATER_HELD):
        for num, words in d.items():
            assert N.SPILL_RE.fullmatch(num) and isinstance(words, str) and len(words) >= 10, num


# ---------------------------------------------------------------- the point, in the county DEC names

def test_the_point_as_given_in_decs_county(both):
    _, after, _ = both
    r = after["1203366"]
    assert (r["lat"], r["lon"], r["coord_source"]) == (42.022236355, -79.464213412, "source")
    assert r["raw"]["point_basis"] == ("Lattitude and Longitude in DEC's spill archive, as given (Lattitude 42.022236355, "
                                       "Longitude -79.464213412): inside Chautauqua County, the county DEC's record names")
    r = after["2600590"]                                    # both blank: no point and no note
    assert r["lat"] is None and "point_note" not in r["raw"] and "point_basis" not in r["raw"]
    assert after["2407631"]["raw"]["county"] == "St Lawrence" and after["2407631"]["lat"] == 44.628794805
    assert N.point_of("40.7831", "-73.9712", "New York")[:2] == (40.7831, -73.9712)          # a borough's county
    assert N.point_of("40.7831", "-73.9712", "Kings")[:2] == (None, None)


def test_a_pair_in_the_other_order_is_read_so_only_in_decs_county(both):
    _, after, _ = both
    r = after["2503308"]                                    # Lattitude -78.907112462, Longitude 42.221052986
    assert (r["lat"], r["lon"], r["coord_source"]) == (42.221052986, -78.907112462, "source")
    assert r["raw"]["point_basis"] == ("Lattitude and Longitude in DEC's spill archive, read in the other order "
                                       "(Lattitude -78.907112462, Longitude 42.221052986): inside Cattaraugus County, the "
                                       "county DEC's record names")
    assert "point_note" not in r["raw"]
    lat, lon, basis, note = N.point_of("-78.907112462", "42.221052986", "Erie")        # another New York county
    assert (lat, lon, basis) == (None, None, None) and note == (
        "DEC's spill archive gives Lattitude -78.907112462 and Longitude 42.221052986. Read in the other order, that "
        "place is outside Erie County, the county DEC's record names, so the record has no point.")
    assert N.point_of("-78.907112462", "42.221052986", None)[3].endswith(
        "Read in the other order, the record names no county to hold the point, so the record has no point.")
    assert N.point_of("-78.907112462", "42.221052986", " ")[:2] == (None, None)
    assert N.point_of("-78.907112462", "42.221052986", "Gotham")[3].endswith(
        "Read in the other order, Gotham is no county of New York's county file, so the record has no point.")
    # a pair inside New York as given is never read the other way round
    assert N.point_of("42.221052986", "-78.907112462", "Erie")[:2] == (None, None)


def test_a_point_as_given_in_new_yorks_box_but_outside_its_county_has_none():
    for lat, lon, county in (("40.5", "-75.0", "Steuben"), ("42.0", "-71.9", "Washington"),
                             ("42.163656983", "-79.044839038", "Chautauqua")):      # New Jersey, Massachusetts, Randolph
        lat_, lon_, basis, note = N.point_of(lat, lon, county)
        assert (lat_, lon_, basis) == (None, None, None)
        assert note.endswith(f"Read as given, that place is outside {county} County, the county DEC's record names, so "
                             "the record has no point.")
    assert N.point_of("13.672761123", "-69.688950618", "St Lawrence")[3].endswith(
        "Read as given or in the other order, that place is outside New York, so the record has no point.")
    assert N.point_of("0", "0", "Erie")[3] == "DEC's spill archive gives Lattitude 0 and Longitude 0. The record has no point."
    assert N.point_of("42.5", "", "Erie")[:2] == (None, None) and N.point_of("x", "-75", "Erie")[:2] == (None, None)
    assert N.point_of("nan", "nan", "Erie")[:2] == (None, None)
    assert N.point_of(" 42.10 ", "-79.25", "Chautauqua")[:2] == (42.1, -79.25)


def test_a_point_on_the_county_line_is_kept_within_the_pad():
    from operations import counties as C
    assert C.COUNTY_PAD_M == 500
    # Sandy Creek, Oswego County, a few hundred metres from Jefferson County's line: DEC names Jefferson
    lat, lon, basis, _ = N.point_of("43.676960276", "-76.172384971", "Jefferson")
    assert (lat, lon) == (43.676960276, -76.172384971)
    assert basis.endswith("within 500 m of the outline of Jefferson County, the county DEC's record names")
    assert N.point_of("43.676960276", "-76.172384971", "Oswego")[2].endswith("inside Oswego County, the county DEC's "
                                                                              "record names")
    assert N.point_of("43.70", "-76.172384971", "Oswego")[:2] == (None, None)       # 2.5 km inside Jefferson


def test_without_the_county_file_no_point_is_used(both, monkeypatch, tmp_path):
    _, _, st = both
    monkeypatch.setattr(N, "COUNTY_FILE", tmp_path / "ny-counties.json")
    monkeypatch.setattr(N, "_COUNTIES", {})
    r = records(st)["1203366"]
    assert r["lat"] is None and r["coord_source"] is None and r["raw"]["point_note"].endswith(
        "Read as given, New York's county file is missing, so the record has no point.")


def test_new_yorks_county_file_is_read_by_this_reader_alone():
    from build import status as B
    assert "NY" not in B.COUNTY_STATES and N.COUNTY_FILE == ROOT / "data" / "reference" / "ny-counties.json"
    rows = B.county_outlines(N.COUNTY_FILE)
    assert len(rows) == 62 and all(g is not None for _, _, g in rows)
    for name in ("St Lawrence", "ST. LAWRENCE", "Kings", "New York", "Richmond", "Bronx", "Queens"):
        assert B.county_named_in(rows, name), name


# ---------------------------------------------------------------- the times

def test_the_times_stay_and_a_difference_is_named(both):
    _, after, st = both
    r = after["2503308"]
    assert r["started_at"] == "2025-07-12T00:00:00-04:00" and r["raw"]["archive"]["SpillDate"] == "2025-07-12 13:33:00"
    assert "archive_times_differ" not in r["raw"]
    e = st["archive"]["spills"]["2503308"]
    minute = {"started_precision": "minute", "reported_precision": "minute"}
    assert N.archive_times(e, "2025-07-12T13:33:00-04:00", "2025-07-12T13:50:00-04:00", minute) == [
        ("RcvdDate", "2025-07-12 13:59:00", "DEC's search app (2025-07-12 13:50:00)")]
    day = {"started_precision": "day", "reported_precision": "day"}
    assert N.archive_times(e, "2025-07-11T00:00:00-04:00", "2025-07-12T00:00:00-04:00", day) == [
        ("SpillDate", "2025-07-12 13:33:00", "the dataset (2025-07-11)")]
    assert N.archive_times(e, "2025-07-12T00:00:00-04:00", None, day) == [
        ("RcvdDate", "2025-07-12 13:59:00", "the dataset (no date)")]
    st2 = copy.deepcopy(st)
    st2["spills"]["2503308"]["lines"][0]["spill_date"] = "2025-07-11T00:00:00.000"
    r = records(st2)["2503308"]
    assert r["started_at"] == "2025-07-11T00:00:00-04:00" and r["raw"]["archive_times_differ"] == ["SpillDate"]
    assert r["raw"]["archive_time_note"] == ("SpillDate in DEC's spill archive reads 2025-07-12 13:33:00; the record "
                                             "keeps the time from the dataset (2025-07-11)")


def _app(spill_date, spill_time, rcvd_date, rcvd_time) -> dict:
    return {"read_at": AT, "detail": {"Spill_Date": spill_date, "Spill_Time": spill_time,
                                      "Date_Spill_Reported": rcvd_date, "Received_Time": rcvd_time, "Waterbody": "",
                                      "Close_Date": "", "Source_Name": "", "Cause_Name": "", "materials": []}}


def test_the_time_note_compares_with_the_time_the_record_keeps(both):
    _, _, st = both
    st["details"] = {"2503308": _app("2025-07-12", "", "2025-07-12", "")}   # the app's clocks blank: the days stand
    r = records(st)["2503308"]
    assert r["time_precision"] == "day" and "archive_times_differ" not in r["raw"]
    st["details"] = {"2503308": _app("2025-07-13", "09:00:00", "2025-07-13", "09:10:00")}     # the app's date differs
    r = records(st)["2503308"]
    assert r["started_at"] == "2025-07-12T00:00:00-04:00" and "archive_times_differ" not in r["raw"]
    st["details"] = {"2503308": _app("2025-07-12", "13:33:00", "2025-07-12", "13:50:00")}     # the app's clock
    r = records(st)["2503308"]
    assert r["raw"]["archive_times_differ"] == ["RcvdDate"] and r["raw"]["archive_time_note"] == (
        "RcvdDate in DEC's spill archive reads 2025-07-12 13:59:00; the record keeps the time from DEC's search app "
        "(2025-07-12 13:50:00)")


def test_the_record_carries_decs_columns_under_decs_names_and_the_file_it_came_from(both):
    _, after, st = both
    r = after["2504881"]
    assert list(r["raw"]["archive"]) == list(N.ARCHIVE_KEPT) + ["materials"]
    assert r["raw"]["archive_file"] == {"url": N.ARCHIVE_URL, "last_modified": LM, "read_at": AT}
    assert "Reported by (DEC's field)" not in r["raw"]["record_note"] and "spill archive" in r["raw"]["record_note"]
    assert "Surface Water as the resource affected" in r["raw"]["record_note"]


# ---------------------------------------------------------------- taking an extract

def test_an_extract_that_is_absent_unreadable_or_not_decs_changes_nothing(tmp_path, extract):
    st = base_state()
    assert N.take_archive(st, tmp_path / "none.json").startswith("no extract here") and "archive" not in st
    (tmp_path / "bad.json").write_text("{not json")
    assert N.take_archive(st, tmp_path / "bad.json").startswith("the extract could not be read")
    for change, word in ((("schema", 2), "not an extract"), (("source", "https://example.org/x.zip"), "not an extract"),
                         (("last_modified", "yesterday"), "gives no Last-Modified"), (("spills", {}), "holds no spill")):
        d = {**copy.deepcopy(extract), change[0]: change[1]}
        assert word in N.take_archive(st, write_extract(tmp_path, d)), change
    d = copy.deepcopy(extract)
    d["spills"]["0912073"]["CallerRemark"] = None
    assert N.take_archive(st, write_extract(tmp_path, d)).startswith("the extract holds a spill the reader cannot read")
    assert "archive" not in st


def test_an_older_extract_changes_nothing_and_a_newer_keeps_a_spill_it_no_longer_holds(tmp_path, extract):
    st = base_state()
    N.take_archive(st, write_extract(tmp_path, extract))
    older = {**copy.deepcopy(extract), "last_modified": "Thu, 24 Dec 2026 11:34:36 GMT"}
    older["spills"]["0912073"]["ReportedBy"] = "Citizen"
    assert N.take_archive(st, write_extract(tmp_path, older)).startswith("the extract is older")
    assert st["archive"]["spills"]["0912073"]["ReportedBy"] == "Responsible Party"
    assert N.take_archive(st, write_extract(tmp_path, extract)) == "the saved extract again"
    newer = {**copy.deepcopy(extract), "last_modified": "Sun, 27 Dec 2026 11:34:36 GMT", "read_at": "2026-12-27T13:00:00Z"}
    del newer["spills"]["0912073"]
    assert N.take_archive(st, write_extract(tmp_path, newer)) == "taken: 17 spills"
    assert st["archive"]["spills"]["0912073"]["gone_since"] == "2026-12-27"
    r = records(st)["0912073"]
    assert r["raw"]["archive_no_longer_lists_since"] == "2026-12-27" and r["farm"]["record_kind"] == "agency_record"


def test_a_short_extract_is_refused(tmp_path, extract):
    st = base_state()
    N.take_archive(st, write_extract(tmp_path, extract))
    short = {**copy.deepcopy(extract), "last_modified": "Sun, 27 Dec 2026 11:34:36 GMT", "read_at": "2026-12-27T13:00:00Z"}
    short["spills"] = dict(list(short["spills"].items())[:15])
    assert "a short extract" in N.take_archive(st, write_extract(tmp_path, short))
    assert len(st["archive"]["spills"]) == 18 and "gone_since" not in json.dumps(st["archive"])


def test_an_extract_stamped_after_the_day_it_was_read_is_refused_and_locks_nothing_out(tmp_path, extract):
    st = base_state()
    ahead = {**copy.deepcopy(extract), "last_modified": "Fri, 25 Dec 2099 11:34:36 GMT"}
    assert N.take_archive(st, write_extract(tmp_path, ahead)) == (
        "the extract's Last-Modified is later than the day after it was read: the saved entries stay")
    assert "archive" not in st
    edge = {**copy.deepcopy(extract), "last_modified": "Sat, 26 Dec 2026 19:59:59 GMT"}      # within the day
    assert N.take_archive(st, write_extract(tmp_path, edge)) == "taken: 18 spills"
    no_read = {k: v for k, v in copy.deepcopy(extract).items() if k != "read_at"}
    assert N.archive_problem(no_read) == "the extract gives no time it was read"
    # a stamp saved before the bound existed orders nothing: a real later extract is taken
    st["archive"]["last_modified"] = "Fri, 25 Dec 2099 11:34:36 GMT"
    later = {**copy.deepcopy(extract), "last_modified": "Sun, 03 Jan 2027 11:34:36 GMT", "read_at": "2027-01-03T13:00:00Z"}
    assert N.take_archive(st, write_extract(tmp_path, later)) == "taken: 18 spills"
    assert st["archive"]["last_modified"] == "Sun, 03 Jan 2027 11:34:36 GMT"


def test_the_job_refuses_a_last_modified_ahead_of_its_clock(tmp_path, extract, capsys):
    with pytest.raises(X.ArchiveError, match="later than the day after this run's clock"):
        X.check_stamp({"last_modified": "Fri, 25 Dec 2099 11:34:36 GMT"}, AT)
    X.check_stamp({"last_modified": LM}, AT)
    X.check_stamp({"last_modified": None}, AT)
    host = Host(zip_bytes(), lm="Fri, 25 Dec 2099 11:34:36 GMT")
    rc, out, _ = run_net(tmp_path, host, extract)
    assert rc == X.FAILED and out is None and host.seen == [("HEAD", None)]
    assert "later than the day after this run's clock" in capsys.readouterr().out
    with pytest.raises(X.ArchiveError, match="later than the day after"):
        X.extract(write_zip(tmp_path), {**STAMP, "last_modified": "Fri, 25 Dec 2099 11:34:36 GMT"}, None, AT)


def test_every_request_asks_for_the_archive_as_stored(tmp_path):
    assert X.HEADERS["Accept-Encoding"] == "identity"
    sent = []
    host = Host(zip_bytes())

    def get(url, headers=None, **kw):
        sent.append(dict(headers or {}))
        return host.get(url, headers=headers, **kw)

    def head(url, headers=None, **kw):
        sent.append(dict(headers or {}))
        return host.head(url, **kw)
    rc = X.main(["--out", str(tmp_path / "o.json"), "--work", str(tmp_path / "w")], get=get, head_fn=head)
    assert rc == 0 and len(sent) == 2 and all(h["Accept-Encoding"] == "identity" for h in sent)


def run_reader(tmp_path, archive: Path, capsys=None):
    out = tmp_path / "out.json"
    rc = N.main(["--at", AT, "--state", str(tmp_path / "s.json"), "--out", str(out), "--raw-dir", str(tmp_path / "raw"),
                 "--file", str(ROWS), "--archive", str(archive)])
    return rc, json.loads(out.read_text())


def test_a_record_keeps_what_it_had_when_the_extract_is_later_absent_or_unreadable(tmp_path, extract, capsys,
                                                                                    monkeypatch):
    monkeypatch.setattr(S, "OFFICIAL_CASE", False)     # the counts below by the reporter alone
    rc, d = run_reader(tmp_path, write_extract(tmp_path, extract))
    first = {r["event_id"]: r for r in d["records"]}
    line = [x for x in capsys.readouterr().out.splitlines() if x.startswith(N.SOURCE_ID + " spill archive:")]
    assert rc == 0 and line == ["ny-dec-spills-farm spill archive: taken: 18 spills; 17 records with an entry, 12 DEC's "
                                "records by their reporter and 0 by DEC's remark, 0 held, 3 water answers from DEC's "
                                "remark, 8 with a point (4 read in the other order)"]
    for gone in (tmp_path / "missing.json", tmp_path / "bad.json"):
        if gone.name == "bad.json":
            gone.write_text("[")
        rc, d = run_reader(tmp_path, gone)
        assert {r["event_id"]: r for r in d["records"]} == first and d["ok"] is True


def test_the_meta_says_what_the_archive_gave(tmp_path, extract, monkeypatch):
    monkeypatch.setattr(S, "OFFICIAL_CASE", False)
    _, d = run_reader(tmp_path, write_extract(tmp_path, extract))
    m = d["meta"]["archive"]
    assert m["note"] == "taken: 18 spills" and m["last_modified"] == LM and m["spills_saved"] == 18
    assert m["records_with_an_entry"] == 17 and m["records_with_a_point"] == 8 and m["times_differ"] == []
    assert m["agency_records_by_reporter"] == ["0370286", "0912073", "1104196", "1203366", "1213910", "1807534",
                                               "2407631", "2503308", "2504881", "2600590", "2603097", "2603924"]
    assert m["agency_records_by_remark"] == [] and m["held"] == [] and m["passed_on"] == ["2301389"]
    assert m["water_by_remark"] == ["2407631", "2600590", "2603924"] and m["water_held"] == []
    assert m["kinds_by_reporter"]["Local Agency"] == {"agency_record": 4, "complaint": 1}
    assert m["points_read_other_order"] == ["1800075", "2503308", "2504881", "2603097"] and m["points_not_used"] == []
    assert d["meta"]["agency_records"] == sum(1 for r in d["records"] if r["farm"]["record_kind"] == "agency_record")
    monkeypatch.setattr(N, "OFFICIAL_REPORTER_FIELD", False)
    _, d = run_reader(tmp_path, write_extract(tmp_path, extract))
    m = d["meta"]["archive"]
    assert m["agency_records_by_remark"] == ["2603924"] and m["passed_on"] == []
    assert m["kinds_by_reporter"]["Local Agency"] == {"agency_record": 1, "complaint": 4}


# ---------------------------------------------------------------- where the extract lives, and the workflows

def test_the_extract_is_a_state_key_and_lives_where_neither_state_archive_packs(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import state_paths as SP
    assert SP.STATE_KEY.fullmatch("state/ny-dec-spills-archive.json")
    for k in ("state/ny-dec-spills-archive.json.tmp", "state/ny-dec-spills-archive.jsonx", "current/ny-dec-spills-archive.json"):
        assert not SP.STATE_KEY.fullmatch(k)
    rel = N.ARCHIVE_PATH.relative_to(N.RAW_DIR.parent.parent).as_posix()
    assert rel == "data/raw/ny-dec-spills-archive.json" and not rel.startswith(SP.BUILD_DIR + "/")
    (tmp_path / "data" / "raw").mkdir(parents=True)
    (tmp_path / rel).write_text("{}")
    assert rel not in SP.raw_paths(tmp_path) and not SP.allowed(rel)


def load_wf(name: str) -> dict:
    d = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text())
    d["on"] = d.pop(True, d.get("on"))
    return d


def test_the_workflow_is_weekly_and_on_dispatch_with_its_own_group_and_never_touches_the_build_state():
    wf = load_wf("ny-spills-archive.yml")
    text = (ROOT / ".github/workflows/ny-spills-archive.yml").read_text()
    cron = wf["on"]["schedule"][0]["cron"].split()
    assert "workflow_dispatch" in wf["on"] and cron[4] == "0" and cron[0] != "7" and len(wf["on"]["schedule"]) == 1
    assert wf["concurrency"]["group"] == "ny-spills-archive" and wf["concurrency"]["cancel-in-progress"] is False
    assert wf["permissions"] == {"contents": "read"} and wf["jobs"]["archive"]["timeout-minutes"] == 180
    for word in ("build.tar.gz", "unpack-build", "pack-build", "lease", "export", "publish", "current/", "WEBSHARE",
                 "proxy_run", "OPENROUTER", "OBL_API_KEY", "contents: write"):
        assert word not in text.split("\njobs:")[1], word
    puts = [ln for ln in text.splitlines() if "r2 object put" in ln]
    assert puts == ["          wrangler r2 object put dirtywaterwatch-data/state/ny-dec-spills-archive.json --file "
                    "ny-dec-spills-archive.json --remote"]
    read = next(s for s in wf["jobs"]["archive"]["steps"] if s.get("name") == "Read the archive")
    assert "set -o pipefail" in read["run"] and "| python3 -I scripts/log_redact.py" in read["run"]
    assert "-m ingest.ny_dec_spills_archive" in read["run"] and not any("secrets." in str(v) for v in read["env"].values())
    refresh = (ROOT / ".github/workflows/refresh.yml").read_text()
    assert "concurrency:\n  group: refresh" in refresh and "ny-spills-archive" not in refresh.split("\njobs:")[0]


def _archive_job(tmp_path, monkeypatch, rc: str, env: dict | None = None, objects: dict | None = None):
    import test_state_workflows as TSW
    TSW.checkout(tmp_path)
    for key, body in (objects or {}).items():
        (tmp_path / "r2" / key).write_text(body)
    # the archive step's interpreter: a stand-in for the module that writes an extract when its exit code is 0
    py = tmp_path / "pipeline/.venv/bin/python"
    py.write_text('#!/bin/sh\nout=""\nwhile [ $# -gt 0 ]; do [ "$1" = --out ] && out="$2"; shift; done\n'
                  'rc="${FAKE_ARCHIVE_RC:-0}"\n[ "$rc" = 0 ] && echo \'{"schema": 1, "stand_in": true}\' > "$out"\n'
                  'echo "ny-dec-spills-archive: stand-in"\nexit "$rc"\n')
    py.chmod(0o755)
    return TSW.simulate("ny-spills-archive.yml", tmp_path, {"FAKE_ARCHIVE_RC": rc, **(env or {})}), TSW


@pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
@pytest.mark.parametrize("rc,saved,failed", [("0", True, False), ("3", False, False), ("1", False, True)])
def test_the_job_uploads_the_extract_once_only_when_it_wrote_a_new_one(tmp_path, monkeypatch, rc, saved, failed):
    r, TSW = _archive_job(tmp_path, monkeypatch, rc)
    assert r["failed"] is failed, r["log"]
    assert TSW.puts(tmp_path) == (["put state/ny-dec-spills-archive.json"] if saved else [])
    if saved:
        assert json.loads((tmp_path / "r2/state/ny-dec-spills-archive.json").read_text())["stand_in"] is True


@pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
def test_the_job_paused_or_without_its_last_extract_reads_and_saves_nothing(tmp_path, monkeypatch):
    (tmp_path / "a").mkdir()
    r, TSW = _archive_job(tmp_path / "a", monkeypatch, "0", objects={"state/PAUSE": ""})
    assert not r["failed"] and r["results"]["read"] == "skipped" and TSW.puts(tmp_path / "a") == []
    (tmp_path / "b").mkdir()
    r, TSW = _archive_job(tmp_path / "b", monkeypatch, "0", {"FAKE_R2_FAIL_GET": "state/ny-dec-spills-archive.json"})
    assert r["failed"] and "the last extract could not be fetched" in r["log"] and TSW.puts(tmp_path / "b") == []


@pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
@pytest.mark.parametrize("case", ["there", "absent", "not_fetched"])
def test_the_refresh_restores_the_extract_read_only_and_never_fails_on_it(tmp_path, case):
    import test_state_workflows as TSW
    TSW.checkout(tmp_path)
    env = {}
    if case == "there":
        (tmp_path / "r2/state/ny-dec-spills-archive.json").write_text('{"schema": 1}')
    if case == "not_fetched":
        (tmp_path / "r2/state/ny-dec-spills-archive.json").write_text('{"schema": 1}')
        env["FAKE_R2_FAIL_GET"] = "state/ny-dec-spills-archive.json"
    r = TSW.simulate("refresh.yml", tmp_path, env)
    assert not r["failed"], r["log"]
    got = tmp_path / "data/raw/ny-dec-spills-archive.json"
    assert got.exists() is (case == "there")
    assert {"there": "New York's spill archive extract restored", "absent": "no New York spill archive extract in R2 yet",
            "not_fetched": "state/ny-dec-spills-archive.json could not be fetched"}[case] in r["log"]
    assert not any("ny-dec-spills-archive" in p for p in TSW.puts(tmp_path))
    steps = [s.get("name", "") for s in load_wf("refresh.yml")["jobs"]["refresh"]["steps"]]
    i = next(i for i, n in enumerate(steps) if n.startswith("Restore New York's spill archive extract"))
    assert i < next(i for i, n in enumerate(steps) if n.startswith("Refresh ("))


# ---------------------------------------------------------------- public texts

def test_the_source_file_declares_the_remarks_and_names_the_archive():
    src = yaml.safe_load((ROOT / "data/sources/ny-dec-spills-farm.yaml").read_text())
    assert src["raw_fields"] == {"reporter_contact": [], "customer_identifier": [],
                                 "description": ["archive.CallerRemark", "archive.DECRemark"]}
    assert ("The bulk archive, read once a week, adds who reported the spill, the caller's and DEC's remarks and a map "
            "point where DEC's coordinates place the spill in its county.") in src["access_detail"]
    assert ("A spill DEC's field says was reported by the responsible party, DEC's staff, the police, a fire or health "
            "department, a local agency or the federal government is listed as DEC's record of a reported spill, as is "
            "a spill whose DEC remark records what DEC's staff found. A spill a public body passed on from another "
            "person's call, and every other spill, is listed as a complaint.") in src["access_detail"]
    assert N.ARCHIVE_URL in src["access_detail"]
    reg = json.loads((ROOT / "data/notice-channels/ny.json").read_text())
    row = next(r for r in reg["channels"] if r["id"] == "ny-dec-spill-incidents")
    assert N.ARCHIVE_URL in row["urls"] and "the archive once a week" in row["note"]
    for text in (row["note"], N.LIMITS):
        assert "a map point where DEC's coordinates place the spill in its county" in text
    assert "A spill a public body passed on from another person's call, and every other spill, is listed as a " \
        "complaint." in row["note"]
    for text in (src["access_detail"], row["note"], N.RECORD_NOTE, N.LIMITS):
        for word in ("never", "no longer", "instead of", "rather than", "not just"):
            assert word not in text.lower(), (word, text[:60])
