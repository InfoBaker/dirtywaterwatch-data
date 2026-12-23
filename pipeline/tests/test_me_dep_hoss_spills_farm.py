"""Maine DEP's spill reports (the HOSS bulk tables) that name manure or another livestock waste
(ingest/me_dep_hoss_spills_farm.py).
fixtures/me_dep_hoss_spills_farm/ holds the six tables as the directory served them on 2026-12-23, cut to 238 spill
numbers: every report or call whose narrative, log note or product names manure or a livestock waste (67), the report
whose location name holds stars (P-368-2016), 150 other reports and 20 calls with no final report, at random. Rows are
as served but for the telephone numbers and e-mail addresses in the free text, replaced by invented ones (555-01xx,
@example.org); the point file is written back with every value quoted, and the narrative archive holds the chosen
narratives in its current member and the first ten in an older copy.
Run from pipeline/: python -m pytest tests/test_me_dep_hoss_spills_farm.py -q
"""
from __future__ import annotations

import copy
import json
import shutil
import sys
import zipfile
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as ST  # noqa: E402
from ingest import me_dep_hoss_spills_farm as M  # noqa: E402
from tests.test_status import NOW, iso  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "me_dep_hoss_spills_farm"
AT = "2026-12-23T16:00:00Z"
D = timedelta(days=1)
KEPT = ["A-305-2004", "A-432-2005", "A-483-2006", "A-520-2015", "A-726-2008", "A-764-2015", "B-270-2024",
        "I-159-2003", "P-147-2022", "P-458-2006", "P-959-2003"]


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(M, "http_get", refuse)
    monkeypatch.setattr(M.time, "sleep", lambda s: None)


def paths(folder: Path = FIX) -> dict:
    return {k: folder / v for k, v in M.FILES.items()}


@pytest.fixture(scope="module")
def read():
    return M.read_tables(paths())


@pytest.fixture(scope="module")
def recs(read):
    state = {}
    M.fold(state, read, AT)
    return {r["source_record_id"]: r for r in M.records(state, AT)}


def kind(text: str) -> bool:
    return M.classify([text])["kept"]


# ---------------------------------------------------------------- the fixture, whole

def test_the_fixture_keeps_eleven_reports_and_counts_the_rest(read, recs):
    assert sorted(recs) == KEPT
    assert read["left_out"] == {
        "a smell alone": 6, "before 2000-01-01": 2, "manure named for something else": 5,
        "manure named only as a place": 5, "manure named only as a possibility or a concern": 7,
        "manure used as a cleanup or soil material": 20,
        "oil, fuel or hydraulic fluid from a manure truck, spreader or pit pump": 11}
    assert read["counts"] == {"report": 214, "log": 238, "narrative": 181, "product": 225, "medium": 249, "point": 32}
    assert all(r["event_type"] == "farm_release" and r["status"] == "unknown" and r["ended_at"] is None
               for r in recs.values())
    assert all(r["event_id"] == f"me-dep-hoss-spills-farm:{k}" for k, r in recs.items())


def test_the_two_complaints_and_their_fields(recs):
    kinds = {k: r["farm"]["record_kind"] for k, r in recs.items()}
    assert sorted(k for k, v in kinds.items() if v == "complaint") == ["B-270-2024", "P-959-2003"]
    assert recs["P-959-2003"]["raw"]["media"] == ["None"]
    assert "NO SPILL HAS OCCURED" in recs["P-959-2003"]["raw"]["record_kind_basis"]
    assert recs["B-270-2024"]["raw"]["record_kind_basis"] == "a call DEP logged, with no final report posted"
    assert recs["B-270-2024"]["farm"]["quantity_as_written"] == "1000 gals of manure"


def test_days_in_maine_from_the_report_and_the_log(recs):
    r = recs["I-159-2003"]
    assert r["started_at"] == "2003-07-14T00:00:00-04:00" and r["reported_at"] == "2003-07-15T00:00:00-04:00"
    assert r["time_precision"] == "day" and r["raw"]["started_basis"] == "ACTUAL_SPILL_DATETIME"
    a = recs["A-483-2006"]                      # the report's date-unknown flag is T: no start
    assert a["started_at"] is None and a["reported_at"] == "2006-08-19T00:00:00-04:00"
    assert recs["P-458-2006"]["started_at"] == "2006-06-12T00:00:00-04:00"


def test_a_water_medium_is_yes_with_the_medium_quoted_first_and_a_named_location_names_the_water(recs):
    r = recs["I-159-2003"]
    assert r["farm"]["water_reached"] == "yes"
    assert r["farm"]["water_reached_words"].startswith("Medium: Inland Surface Water")
    assert r["waterbody_text"] == "UNNAMED TRIB TO SOUTH PAERLY BROOK"
    assert "Sewers are considered inland surface water" in r["raw"]["medium_definitions"]["Inland Surface Water"]
    a = recs["A-483-2006"]
    assert a["farm"]["water_reached"] == "yes" and "liquid manure was discharged" in a["farm"]["water_reached_words"]
    assert a["waterbody_text"] is None                       # "the stream", "the pond": no name
    assert recs["A-305-2004"]["farm"]["water_reached"] == "not stated"


def test_the_point_from_the_point_file_as_given(recs):
    r = recs["I-159-2003"]
    assert (r["lat"], r["lon"], r["coord_source"]) == (47.187772, -68.497176, "source")
    assert "7/15/2003 11:30:00 AM" in r["raw"]["point_basis"]
    assert recs["A-305-2004"]["lat"] == 44.772182
    assert recs["P-458-2006"]["lat"] is None                  # no point in the file


def test_the_material_animal_quantity_and_cause_as_written(recs):
    assert recs["P-458-2006"]["farm"]["material_as_written"] == "chicken manure"
    assert recs["P-458-2006"]["farm"]["animal"] == "poultry"
    assert recs["P-458-2006"]["farm"]["quantity_as_written"] == "1 cu. yds."
    assert recs["A-432-2005"]["farm"]["quantity_as_written"] == "3 cu. yds."     # code 55: the material of the report
    assert recs["A-520-2015"]["farm"]["animal"] == "cattle"
    assert "quantity_as_written" not in recs["A-726-2008"]["farm"]              # its product row is the diesel's
    assert recs["A-726-2008"]["farm"]["cause_as_written"] == "Accident - Transportation"
    assert "cause_as_written" not in recs["P-959-2003"]["farm"]                 # "Other - No Cause"


def test_the_narrative_and_the_place_are_kept_as_written(recs):
    r = recs["A-483-2006"]
    assert "liquid manure was discharged down the embankment" in r["raw"]["narrative"]
    assert r["raw"]["location_name"] == "JAMES & SALLY FERNALD" and r["raw"]["town"] == "TROY"
    assert r["source_url"] == "https://www.maine.gov/dep/ftp/hoss/"
    assert r["raw"]["lookup"].endswith("spill number A-483-2006")


def test_the_floor_leaves_out_the_reports_before_2000(read):
    assert "B-398-1998" not in read["reports"] and "A-401-1999" not in read["reports"]


# ---------------------------------------------------------------- the rule, both ways

@pytest.mark.parametrize("text", [
    "Several tons of chicken manure also spilled out of the trailer dump.",
    "The spilled cow manure was removed from the road way.",
    "As a result, liquid manure was discharged down the embankment, into the stream.",
    "Some diesel fuel spilled onto the shoulder of the road along with many cubic yards of chicken manure.",
    "The accident spread chicken manure at a high rate of speed onto the lawn.",
    "Manure truck rollover small amount of engine oil and 1000 gals of manure to forested wetland area.",
    "He reported it to be cow manure (ripe manure, but cow manure) not human sewage or septage.",
    "A truck hauling liquified manure tipped over spilling several yards of the material.",
    "Animal waste washed into the brook.",
])
def test_a_release_or_an_identification_of_the_waste_is_kept(text):
    assert kind(text), text


@pytest.mark.parametrize("text,why", [
    ("An estimated 10 gallons of hydraulic oil had spilled to the ground when a hose broke on a manure truck.",
     "equipment"),
    ("While landspreading (manure) at a farm, a truck lost approximately 20 gallons of diesel fuel.", "equipment"),
    ("The dump truck had been hauling manure when the suspension failed.", "equipment"),
    ("It was mixed with manure and spread at the back of the property.", "cleanup"),
    ("The soil was treated in place using manure.", "cleanup"),
    ("The hole was about 6 feet from a very large manure pile.", "place"),
    ("Oil leaked into a puddle of standing water amongst manure.", "place"),
    ("Ms. Doe reported noxious odors from a field fertilized and manured.", "smell"),
    ("Rita was concerned that manure may have gotten into the stream.", "possibility"),
    ("Mr. Doe had called concerned with both cow manure and oil washing onto his property.", "possibility"),
    ("He also had lots of manure.", "other"),
])
def test_a_near_miss_is_left_out_with_its_reason(text, why):
    c = M.classify([text])
    assert not c["kept"] and c["reason"] == why, text


def test_a_report_whose_media_are_only_the_air_is_a_smell(read):
    # P-790-2006 and P-333-2007: chicken manure spread on fields, medium Atmosphere
    assert "P-790-2006" not in read["reports"] and "P-333-2007" not in read["reports"]


def test_the_report_row_with_stars_in_its_location_is_read_back_into_its_fields():
    rows, counts = M.star_rows(FIX / "spill_report.txt", 36)
    r = rows["P-368-2016"]
    assert len(r) == 38 and counts[38] == 1
    f = M.fix_report(r)
    assert len(f) == 36 and f[M.R_TOWN] == r[15] and f[M.R_CAUSE] == r[-1] and "*" in f[M.R_LOC_NAME]


def test_the_narratives_are_read_from_the_newest_member(read):
    with zipfile.ZipFile(FIX / "spill_report_narrative.zip") as zf:
        assert M.narrative_member(zf).filename == "appnatres/spills/extract/spill_report_narrative.txt"
    assert read["counts"]["narrative"] == 181


# ---------------------------------------------------------------- the network and the saved state

class Resp:
    def __init__(self, body: bytes, status: int = 200, headers=None, redirect=False):
        self.body, self.status_code, self.headers, self.is_redirect = body, status, headers or {}, redirect

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


class Host:
    """The directory from a folder: each file with an ETag; a matching If-None-Match answers 304."""

    def __init__(self, monkeypatch, folder: Path = FIX, tag: str = "a", status: dict | None = None):
        self.folder, self.tag, self.status, self.seen = folder, tag, status or {}, []

        def get(url, **k):
            name = url.rsplit("/", 1)[1]
            h = k.get("headers") or {}
            self.seen.append((name, "If-None-Match" in h))
            if name in self.status:
                return Resp(b"", status=self.status[name], redirect=self.status[name] in (301, 302))
            etag = f'"{self.tag}-{name}"'
            if h.get("If-None-Match") == etag:
                return Resp(b"", status=304)
            return Resp((self.folder / name).read_bytes(), headers={"ETag": etag, "Last-Modified":
                                                                    "Sat, 19 Dec 2026 21:30:49 GMT"})
        monkeypatch.setattr(M, "http_get", get)


def run(tmp_path, at=AT):
    out = tmp_path / "out.json"
    rc = M.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out)])
    return rc, json.loads(out.read_text())


def test_a_first_run_reads_the_six_files_and_a_day_later_six_304s_read_nothing(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    rc, doc = run(tmp_path)
    assert rc == 0 and doc["ok"] and sorted(r["source_record_id"] for r in doc["records"]) == KEPT
    assert len(h.seen) == 6 and not any(c for _, c in h.seen)
    run(tmp_path, "2026-12-24T10:00:00Z")                     # within the day: no request
    assert len(h.seen) == 6
    rc, doc = run(tmp_path, "2026-12-24T16:00:00Z")
    assert len(h.seen) == 12 and all(c for _, c in h.seen[6:])
    assert doc["ok"] and doc["meta"]["table"]["note"] == "unchanged" and len(doc["records"]) == 11


def test_one_changed_file_reads_all_six_again(tmp_path, monkeypatch):
    Host(monkeypatch)
    run(tmp_path)
    h = Host(monkeypatch)
    h.tag = "a"
    orig = M.http_get

    def get(url, **k):
        if url.endswith("spill_log.txt"):
            k = {**k, "headers": {}}                          # the log changed: its validator no longer matches
        return orig(url, **k)
    monkeypatch.setattr(M, "http_get", get)
    rc, doc = run(tmp_path, "2026-12-24T16:00:00Z")
    names = [n for n, _ in h.seen]
    assert len(names) == 11 and doc["ok"] and len(doc["records"]) == 11      # 6 conditional, 5 whole again


@pytest.mark.parametrize("status", [500, 302, 404])
def test_a_failed_request_keeps_the_saved_records_and_the_old_validators(tmp_path, monkeypatch, status):
    Host(monkeypatch)
    run(tmp_path)
    before = json.loads((tmp_path / "s.json").read_text())["files"]
    Host(monkeypatch, tag="b", status={"report_product_found.txt": status})
    rc, doc = run(tmp_path, "2026-12-24T16:00:00Z")
    state = json.loads((tmp_path / "s.json").read_text())
    assert not doc["ok"] and len(doc["records"]) == 11 and state["files"] == before
    assert state["table"]["last_failure"]["at"] == "2026-12-24T16:00:00Z"


def changed_copy(tmp_path: Path, edit) -> Path:
    folder = tmp_path / "host"
    shutil.copytree(FIX, folder)
    edit(folder)
    return folder


@pytest.mark.parametrize("what", ["short_report", "relaid_log", "point_header", "no_member", "big_member"])
def test_a_short_or_changed_table_keeps_the_saved_records(tmp_path, monkeypatch, what):
    Host(monkeypatch)
    run(tmp_path)

    def edit(folder: Path):
        if what == "short_report":
            lines = (folder / "spill_report.txt").read_bytes().split(b"\r\n")
            (folder / "spill_report.txt").write_bytes(b"\r\n".join(lines[:150]))
        elif what == "relaid_log":
            text = (folder / "spill_log.txt").read_bytes().replace(b"*", b"*extra*", 1)
            lines = text.split(b"\r\n")
            (folder / "spill_log.txt").write_bytes(b"\r\n".join(x + b"*new" if x else x for x in lines))
        elif what == "point_header":
            t = (folder / "report_spill_point.txt").read_text(encoding="latin-1")
            (folder / "report_spill_point.txt").write_text(t.replace("LATITUDE", "Y", 1), encoding="latin-1")
        elif what == "no_member":
            with zipfile.ZipFile(folder / "spill_report_narrative.zip", "w") as z:
                z.writestr("readme.txt", "nothing")
        elif what == "big_member":
            pass
    folder = changed_copy(tmp_path, edit)
    if what == "big_member":
        monkeypatch.setattr(M, "MAX_EXPANDED", 1000)
    Host(monkeypatch, folder=folder, tag="b")
    rc, doc = run(tmp_path, "2026-12-24T16:00:00Z")
    assert not doc["ok"] and len(doc["records"]) == 11, what


def test_an_oversized_answer_is_refused_while_it_is_received(tmp_path, monkeypatch):
    Host(monkeypatch)
    monkeypatch.setattr(M, "MAX_BYTES", 10_000)
    rc, doc = run(tmp_path)
    assert not doc["ok"] and rc == 1 and doc["records"] == []


def drop(folder: Path, num: str, names=("spill_report.txt", "spill_log.txt", "report_product_found.txt",
                                         "report_inc_medium.txt")) -> None:
    for name in names:
        lines = (folder / name).read_bytes().split(b"\r\n")
        (folder / name).write_bytes(b"\r\n".join(x for x in lines if not x.startswith(num.encode() + b"*")))


def drop_narrative(folder: Path, num: str) -> None:
    with zipfile.ZipFile(FIX / "spill_report_narrative.zip") as zf:
        members = [(i, zf.read(i)) for i in zf.infolist()]
    with zipfile.ZipFile(folder / "spill_report_narrative.zip", "w") as z:
        for info, body in members:
            text, out, skip = body.decode("latin-1"), [], False
            for line in text.split("\n"):
                m = M.START.match(line)
                if m:
                    skip = m.group(1) == num
                if not skip:
                    out.append(line)
            z.writestr(info, "\n".join(out).encode("latin-1"))


def test_a_report_row_gone_while_its_log_and_narrative_stay_keeps_its_report_fields(tmp_path, monkeypatch):
    Host(monkeypatch)
    run(tmp_path)
    folder = changed_copy(tmp_path, lambda f: drop(f, "A-305-2004", ("spill_report.txt",)))
    Host(monkeypatch, folder=folder, tag="b")
    rc, doc = run(tmp_path, "2026-12-30T16:00:00Z")
    r = next(r for r in doc["records"] if r["source_record_id"] == "A-305-2004")
    assert doc["ok"] and r["farm"]["record_kind"] == "agency_record" and r["raw"]["town"] == "SKOWHEGAN"
    assert r["raw"]["missing_from_source"] == {"spill_report.txt": "2026-12-30"}
    assert r["started_at"] == "2004-05-27T00:00:00-04:00"


def test_a_report_gone_from_every_table_keeps_its_record(tmp_path, monkeypatch):
    Host(monkeypatch)
    run(tmp_path)

    def edit(folder: Path):
        drop(folder, "A-305-2004")
        drop_narrative(folder, "A-305-2004")
    folder = changed_copy(tmp_path, edit)
    Host(monkeypatch, folder=folder, tag="b")
    rc, doc = run(tmp_path, "2026-12-30T16:00:00Z")
    r = next(r for r in doc["records"] if r["source_record_id"] == "A-305-2004")
    assert doc["ok"] and r["raw"]["no_longer_listed_since"] == "2026-12-30"
    assert r["raw"]["last_seen_in_source"] == "2026-12-23" and r["farm"]["record_kind"] == "agency_record"


def test_the_run_limit_is_25_minutes_and_no_request_starts_after_it(tmp_path, monkeypatch):
    assert M.RUN_LIMIT_S == 25 * 60
    h = Host(monkeypatch)
    monkeypatch.setattr(M, "RUN_LIMIT_S", 0)
    rc, doc = run(tmp_path)
    assert h.seen == [] and not doc["ok"]


def test_the_scratch_files_are_removed(tmp_path, monkeypatch):
    made = []
    real = M.tempfile.mkdtemp

    def mk(**k):
        made.append(real(**k))
        return made[-1]
    monkeypatch.setattr(M.tempfile, "mkdtemp", mk)
    Host(monkeypatch)
    run(tmp_path)
    assert made and not Path(made[0]).exists()


def test_an_error_text_never_reaches_the_output(tmp_path, monkeypatch):
    import requests

    def boom(url, **k):
        raise requests.ConnectionError("HTTPSConnectionPool(host='www.maine.gov', port=443): Max retries exceeded "
                                       "with url: /dep/ftp/hoss/spill_report.txt?token=abc123")
    monkeypatch.setattr(M, "http_get", boom)
    rc, doc = run(tmp_path)
    assert "abc123" not in json.dumps(doc) and "abc123" not in (tmp_path / "s.json").read_text()


# ---------------------------------------------------------------- the status build

def test_status_a_complaint_colours_nothing_and_a_report_that_reached_water_is_a_farm_release(recs):
    c = copy.deepcopy(recs["P-959-2003"])
    c["reported_at"] = c["started_at"] = iso(NOW - 2 * D)
    assert ST.event_intervals(c, "ME", NOW) == []
    r = copy.deepcopy(recs["A-483-2006"])
    r["reported_at"] = iso(NOW - 2 * D)
    ivs = ST.event_intervals(r, "ME", NOW)
    assert ivs and all(iv["category"] == "farm" for iv in ivs)


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_the_law_entry_the_register_row_and_the_step_list_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    src = (root / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text()
    assert f'id: "{M.SOURCE_ID}"' in src and 'event_types: ["farm_release"]' in src
    assert "report_contact.txt is not read" in src
    assert "Documents shared at maine.gov/dep/ftp are publicly available" in src
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert law["ME"]["read_by_site"] == [M.SOURCE_ID]
    reg = json.loads((root / "data" / "notice-channels" / "me.json").read_text())
    assert any(M.SOURCE_ID in (r.get("sources") or []) for r in reg["channels"])
    assert "me_dep_hoss_spills_farm" in (root / "Makefile").read_text()


# ---------------------------------------------------------------- a release said in the negative, a scoped exclusion

@pytest.mark.parametrize("text", [
    "Manure did not spill.",
    "No manure was released.",
    "Manure will be released next week.",
    "Oil leaked to a stone wall and manure pile.",
    "Chicken waste from the processing plant was dumped into the ditch.",
])
def test_no_release_of_the_waste_is_left_out(text):
    assert not kind(text), text


@pytest.mark.parametrize("text", [
    "A manure lagoon overflowed into the stream.",
    "The manure spilled while crews used sand to contain it.",
    "Pig wastewater spilled into the brook.",
    "Poultry litter spilled into the stream.",
    "Diesel and manure spilled into the stream.",
])
def test_a_release_the_old_exclusions_hid_is_kept(text):
    assert kind(text), text


def test_a_cut_row_never_takes_the_next_report_and_its_saved_values_stand(tmp_path, monkeypatch):
    Host(monkeypatch)
    run(tmp_path)

    def edit(folder: Path):
        lines = (folder / "spill_report.txt").read_bytes().split(b"\r\n")
        cut = [b"*".join(x.split(b"*")[:11]) if x.startswith(b"A-305-2004*") else x for x in lines]
        (folder / "spill_report.txt").write_bytes(b"\r\n".join(cut))
    folder = changed_copy(tmp_path, edit)
    rows, counts = M.star_rows(folder / "spill_report.txt", 36)
    assert "A-305-2004" not in rows and counts[11] == 1
    nxt = [x for x in (folder / "spill_report.txt").read_bytes().split(b"\r\n")]
    after = nxt[[i for i, x in enumerate(nxt) if x.startswith(b"A-305-2004*")][0] + 1].split(b"*", 1)[0].decode()
    assert after in rows                                   # the report after it is its own row
    Host(monkeypatch, folder=folder, tag="b")
    rc, doc = run(tmp_path, "2026-12-30T16:00:00Z")
    r = next(r for r in doc["records"] if r["source_record_id"] == "A-305-2004")
    assert doc["ok"] and r["raw"]["town"] == "SKOWHEGAN" and r["farm"]["record_kind"] == "agency_record"
    assert r["raw"]["missing_from_source"] == {"spill_report.txt": "2026-12-30"}


def test_a_code_55_row_that_names_another_material_gives_no_quantity():
    saved = {"products": [["X-1-2020", "55", "NON-CHEMICAL NON-OIL SPECIFIED IN REPORT", "Sand", "3", "Y", "cu. yds.",
                           "ESTIMATE", "T"]], "narrative": "Manure spilled onto the road."}
    assert M.quantity(saved) == {}
    saved["products"][0][3] = ""
    assert M.quantity(saved)["quantity_as_written"] == "3 cu. yds."


def test_a_point_outside_maines_outline_is_no_point(monkeypatch):
    from shapely.geometry import box
    monkeypatch.setitem(M._OUTLINES, "ME", box(-71.0, 43.0, -66.9, 47.5))     # a stand-in outline east of New Hampshire
    assert not M.in_state(44.0, -71.1)                                      # New Hampshire, inside the box
    assert M.in_state(44.772182, -69.676129)


def test_a_slow_answer_past_the_run_limit_is_refused_while_it_is_received(tmp_path, monkeypatch):
    t = [0.0]
    monkeypatch.setattr(M.time, "monotonic", lambda: t[0])

    class Slow(Resp):
        def iter_content(self, n):
            for i in range(0, len(self.body), n):
                t[0] += 1000                    # each piece arrives a thousand seconds after the one before
                yield self.body[i:i + n]
    body = (FIX / "spill_report.txt").read_bytes() * 3
    monkeypatch.setattr(M, "http_get", lambda url, **k: Slow(body))
    with pytest.raises(M.TableError, match="time limit"):
        M._get(M.BASE + "spill_report.txt", M.Requests(1), 1500.0, {}, tmp_path / "x", None)


@pytest.mark.parametrize("text,kept", [
    ("Oil spilled beside the manure lagoon.", False),
    ("Manure will eventually be released tomorrow.", False),
    ("The crew did not spread manure onto the road.", False),
    ("The crew will spread manure onto the road.", False),
    ("Manure and oil overflowed into the stream.", True),
    ("The truck spilled oil and manure into the stream.", True),
])
def test_a_place_after_the_verb_a_negated_or_future_spread_and_joined_materials(text, kept):
    assert kind(text) is kept, text


def test_a_cut_product_row_beside_a_complete_one_keeps_the_saved_products(tmp_path, monkeypatch):
    Host(monkeypatch)
    run(tmp_path)

    def edit(folder: Path):
        lines = (folder / "report_product_found.txt").read_bytes().split(b"\r\n")
        out = []
        for x in lines:
            if x.startswith(b"P-458-2006*"):
                out.append(b"*".join(x.split(b"*")[:5]))                     # the manure row cut short
                out.append(b"P-458-2006*55*NON-CHEMICAL NON-OIL SPECIFIED IN REPORT*Sand*1*Y*cu. yds.*ESTIMATE*F")
            else:
                out.append(x)
        (folder / "report_product_found.txt").write_bytes(b"\r\n".join(out))
    folder = changed_copy(tmp_path, edit)
    Host(monkeypatch, folder=folder, tag="b")
    for at in ("2026-12-30T16:00:00Z", "2027-01-06T16:00:00Z"):
        rc, doc = run(tmp_path, at)
        r = next(r for r in doc["records"] if r["source_record_id"] == "P-458-2006")
        assert doc["ok"] and r["farm"]["quantity_as_written"] == "1 cu. yds."
        assert r["raw"]["missing_from_source"] == {"report_product_found.txt": "2026-12-30"}
