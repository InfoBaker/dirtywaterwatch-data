"""The CSV downloads (export/csv.py, docs/data-downloads.md): fixed columns, RFC 4180 quoting, newest first,
a file per water, operator and state plus all-reports per year, only public fields, and the page link rule.
Run from pipeline/: python -m pytest tests -q
"""
from __future__ import annotations

import csv
import inspect
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import status as status_mod  # noqa: E402
from common import PERSONAL_KEYS, event  # noqa: E402
from export import build as X  # noqa: E402
from export import csv as csv_export  # noqa: E402

HEADER = ("event_id,water,water_slug,state,operator,operator_id,outlet_id,outlet_name,event_type,category,status,started_at,"
          "ended_at,end_reported,volume_gal,volume_text,lat,lon,towns,source_id,source_name,record_id,published_at,"
          "reported_at,source_updated_at,retrieved_at,report_url,notice_url,site_url,duplicate_of,superseded_by,sampled_at,time_precision,ended_at_precision,"
          "report_kind,cause,weather,rainfall_in,rainfall_label,duration_text,volume_qualifier,volume_method,volume_to_water_gal,"
          "overflow_point,town_named,later_volume_gal,later_volume_text,later_volume_qualifier,later_record_kind,"
          "later_record_published_at,later_record_id,linked_record_ids,notice_volume_gal,notice_record_id,"
          "listed_without_colour,resolution,notes,"
          "description,location_description,rate_text,volume_estimate_gal,volume_estimate_low_gal,"
          "volume_estimate_high_gal,volume_estimate_bound,volume_estimate_basis,end_estimate_at,end_estimate_basis,water_reach,confirmation_method,source_end_date,source_end_text,source_status,sample_analyte,sample_result_text,sample_unit,sample_qualifier,sample_date,toxin,release_url,result_source_url,result_observed_at,sample_results_json,place_basis,place_tier,place_method,place_precision_m,"
          "farm_record_kind,farm_material,farm_animal,farm_water_reached,farm_quantity,farm_recovered,farm_cause,"
          "farm_facility,farm_fish_kill,farm_drain_entered,farm_case_status,listed_operation_id,"
          "listed_operation_number,farm_complaint_date,farm_complaint_date_title,"
          "average_volume_gal,average_volume_years,average_volume_method").split(",")
AS_OF = "2026-11-02T12:00:00Z"


@pytest.fixture(autouse=True)
def covered_states(monkeypatch):
    monkeypatch.setattr(status_mod, "_STATES", {"MA", "CT"})       # event_state() without reading the data files


def ev(rid, started="2026-10-20T10:00:00-04:00", **kw):
    """A public event as export() writes it: the common.event() record plus the placement fields."""
    base = dict(source_id="ma-massdep", source_record_id=rid, event_type="cso", status="ended", started_at=started,
                ended_at="2026-10-20T12:00:00-04:00", npdes_permit="MA0101613", discharger_id="ma-springfield-wsc",
                discharger_name="Springfield Water and Sewer Commission", water_slugs=["connecticut-river-ma"],
                outfall_id="SPR010", outfall_name="Clinton Street", lat=42.1, lon=-72.59, volume_gal=35500000,
                volume_text="35.5 MG", source_url="https://eeaonline.eea.state.ma.us/portal/x", fetched_at="2026-11-02T10:45:00Z",
                published_at="2026-10-20T15:00:00-04:00")
    base.update(kw)
    e = event(**base)
    e["fixture"] = False
    return e


WATERS = [
    {"slug": "connecticut-river-ma", "name": "Connecticut River", "state": "MA", "towns": ["Springfield"], "events": []},
    {"slug": "mill-river-ma", "name": "Mill River", "state": "MA", "towns": [], "events": []},          # no reports
]
DISCHARGERS = [
    {"id": "ma-springfield-wsc", "name": "Springfield Water and Sewer Commission", "npdes_permit": "MA0101613",
     "towns": ["Springfield", "Agawam"]},
    {"id": "ma-empty-operator", "name": "Empty Operator", "npdes_permit": "MA0000001", "towns": []},
]


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def header_of(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as f:
        return next(csv.reader(f))


def write(tmp_path, events, waters=None, dischargers=None, **kw):
    out = tmp_path / "csv"
    counts = csv_export.write_csvs(events, WATERS if waters is None else waters,
                                   DISCHARGERS if dischargers is None else dischargers, out,
                                   page_ids=kw.pop("page_ids", set()), **kw)
    return out, counts


def test_files_and_columns(tmp_path):
    events = [ev("1"), ev("2", water_slugs=[], waterbody_text="Mystery Brook")]
    out, counts = write(tmp_path, events)
    files = sorted(str(p.relative_to(out)) for p in out.rglob("*.csv"))
    assert files == ["all-reports-2026.csv", "operator/ma-springfield-wsc.csv", "state/ma.csv",
                     "water/connecticut-river-ma.csv"]          # no file for a water or operator with no reports
    assert counts["files"] == 4 and counts["water"] == 1 and counts["operator"] == 1 and counts["state"] == 1
    for p in out.rglob("*.csv"):
        assert header_of(p) == HEADER, p
    assert csv_export.COLUMNS == HEADER
    r = read(out / "water/connecticut-river-ma.csv")[0]
    assert r == {
        "event_id": "ma-massdep:1", "water": "Connecticut River", "water_slug": "connecticut-river-ma", "state": "MA",
        "operator": "Springfield Water and Sewer Commission", "operator_id": "ma-springfield-wsc", "outlet_id": "SPR010",
        "outlet_name": "Clinton Street", "event_type": "cso", "category": "sewage", "status": "ended",
        "started_at": "2026-10-20T10:00:00-04:00",
        "ended_at": "2026-10-20T12:00:00-04:00", "end_reported": "true", "volume_gal": "35500000", "volume_text": "35.5 MG",
        "lat": "42.1", "lon": "-72.59", "towns": "Springfield;Agawam", "source_id": "ma-massdep", "source_name": "",
        "record_id": "1", "published_at": "2026-10-20T15:00:00-04:00", "reported_at": "", "source_updated_at": "",
        "retrieved_at": "2026-11-02T10:45:00Z", "report_url": "https://eeaonline.eea.state.ma.us/portal/x", "notice_url": "",
        # no page of its own (page_ids is empty here): its row on the state-year archive page
        "site_url": "https://dirtywaterwatch.org/discharges/ma/2026/#ma-massdep~3A1", "duplicate_of": "", "superseded_by": "", "sampled_at": "", "time_precision": "", "ended_at_precision": "",
            # no detail or later record on this record (tests/test_event_detail.py fills them)
            **{k: "" for k in HEADER[HEADER.index("report_kind"):]}}


def test_text_is_utf8_crlf_and_a_comma_and_quote_are_quoted(tmp_path):
    e = ev("1", outfall_name='Main St, "North" outlet', volume_text="1,200 gal\nest.", waterbody_text="Rivière")
    out, _ = write(tmp_path, [e])
    raw = (out / "all-reports-2026.csv").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")                                  # no byte-order mark
    text = raw.decode("utf-8")
    assert '"Main St, ""North"" outlet"' in text                                # RFC 4180: quote the field, double the quote
    assert '"1,200 gal\nest."' in text                                          # a line break inside a field is quoted
    assert text.startswith(",".join(HEADER) + "\r\n") and text.endswith("\r\n")
    r = read(out / "all-reports-2026.csv")[0]
    assert r["outlet_name"] == 'Main St, "North" outlet' and r["volume_text"] == "1,200 gal\nest."


def test_text_that_a_spreadsheet_would_run_gets_an_apostrophe_numbers_do_not(tmp_path):
    e = ev("-7", outfall_name="=HYPERLINK(\"http://x\")", volume_text="-", discharger_name="+Plant", lon=-72.5, lat=-1.25)
    out, _ = write(tmp_path, [e])
    r = read(out / "all-reports-2026.csv")[0]
    assert r["outlet_name"].startswith("'=") and r["volume_text"] == "'-" and r["operator"] == "'+Plant"
    assert r["record_id"] == "'-7"
    assert r["lon"] == "-72.5" and r["lat"] == "-1.25"                          # coordinates are numbers, left alone


def test_newest_first_in_every_file_and_ties_by_id(tmp_path):
    old, new, mid = ev("old", "2025-01-01T00:00:00-05:00"), ev("new", "2026-10-30T09:00:00-04:00"), ev("mid", "2026-06-01T00:00:00-04:00")
    undated = ev("undated", None, ended_at=None, reported_at="2026-08-01T00:00:00-04:00", status="unknown")  # reported time stands in
    tie_b, tie_a = ev("b", "2026-09-01T00:00:00-04:00"), ev("a", "2026-09-01T00:00:00-04:00")
    waters = [{**WATERS[0], "events": [e["event_id"] for e in (old, new, mid, undated, tie_b, tie_a)]}, WATERS[1]]
    out, _ = write(tmp_path, [old, new, mid, undated, tie_b, tie_a], waters=waters)
    want = ["new", "a", "b", "undated", "mid", "old"]       # undated sits at its report time (08-01), after the 09-01 pair
    for rel in ("water/connecticut-river-ma.csv", "operator/ma-springfield-wsc.csv", "state/ma.csv"):
        assert [r["record_id"] for r in read(out / rel)] == want, rel
    # all-reports: a file per year, the newest year's holds the undated one, each newest first
    assert [r["record_id"] for r in read(out / "all-reports-2026.csv")] == want[:-1]
    assert [r["record_id"] for r in read(out / "all-reports-2025.csv")] == ["old"]


def test_a_water_or_operator_with_no_reports_gets_no_file(tmp_path):
    # the site links a file only when it exists; empty files for 2,500 operators passed the host's file cap
    out, _ = write(tmp_path, [ev("1")])
    assert not (out / "water/mill-river-ma.csv").exists() and not (out / "operator/ma-empty-operator.csv").exists()
    assert (out / "water").is_dir() and (out / "operator").is_dir()


def test_an_unplaced_report_is_in_state_and_all_reports_but_in_no_water_file(tmp_path):
    placed, unplaced = ev("1"), ev("2", water_slugs=[], waterbody_text="Mystery Brook")
    waters = [{**WATERS[0], "events": [placed["event_id"]]}, WATERS[1]]
    out, _ = write(tmp_path, [placed, unplaced], waters=waters)
    ids = lambda rel: {r["record_id"] for r in read(out / rel)}                 # noqa: E731
    assert ids("all-reports-2026.csv") == {"1", "2"} and ids("state/ma.csv") == {"1", "2"}
    assert ids("water/connecticut-river-ma.csv") == {"1"} and not (out / "water/mill-river-ma.csv").exists()
    r = next(r for r in read(out / "all-reports-2026.csv") if r["record_id"] == "2")
    assert r["water_slug"] == "" and r["water"] == "Mystery Brook"              # the source's own wording, no slug
    assert ids("operator/ma-springfield-wsc.csv") == {"1", "2"}                 # still the operator's report


def test_a_water_file_holds_what_the_water_page_lists_including_upstream_reports(tmp_path):
    upstream = ev("up", water_slugs=["mill-river-ma"])
    waters = [{**WATERS[0], "events": [upstream["event_id"]]}, {**WATERS[1], "events": [upstream["event_id"]]}]
    out, _ = write(tmp_path, [upstream], waters=waters)
    assert [r["water_slug"] for r in read(out / "water/connecticut-river-ma.csv")] == ["mill-river-ma"]
    assert [r["record_id"] for r in read(out / "water/mill-river-ma.csv")] == ["up"]


def test_duplicates_are_included_with_duplicate_of_and_superseded_by_columns(tmp_path):
    first, copy = ev("1"), ev("2", source_id="echo-sewer-overflow", duplicate_of="ma-massdep:1")
    out, _ = write(tmp_path, [first, copy])
    assert header_of(out / "all-reports-2026.csv")[29:31] == ["duplicate_of", "superseded_by"]
    rows = {r["record_id"]: r for r in read(out / "all-reports-2026.csv")}
    assert rows["2"]["duplicate_of"] == "ma-massdep:1" and rows["1"]["duplicate_of"] == ""
    assert {r["record_id"] for r in read(out / "state/ma.csv")} == {"1", "2"}


def test_no_underscore_key_and_no_personal_field_reaches_a_csv(tmp_path):
    e = ev("1")
    # what a bug could let through: private keys and personal fields at the top level and inside raw
    e.update({"_fixture": "UNDERSCORE-TOP", "_file": "UNDERSCORE-FILE", "reporter_name": "REPORTER-JANE",
              "contact_email": "CONTACT-MAIL", "inspector": "INSPECTOR-BOB", "phone": "PHONE-NUMBER",
              "submitted_by": "SUBMITTER", "operator_name": "OPERATOR-PERSON"})
    e["raw"] = {"_facility_url": "https://internal.example/UNDERSCORE-RAW", "reporter": "RAW-REPORTER",
                "contact_phone": "RAW-PHONE", "municipality": "Springfield", "note": "RAW-NOTE"}
    out, _ = write(tmp_path, [e])
    text = "".join(p.read_text(encoding="utf-8") for p in out.rglob("*.csv"))
    for secret in ("UNDERSCORE", "REPORTER", "CONTACT-MAIL", "INSPECTOR", "PHONE", "SUBMITTER", "OPERATOR-PERSON",
                   "RAW-NOTE", "internal.example"):
        assert secret not in text, secret
    for col in csv_export.COLUMNS:
        assert not col.startswith("_")
        # operator / operator_id name the sewer operator, an organisation (the registry's discharger), not a person
        assert not PERSONAL_KEYS.search(col) or col in ("operator", "operator_id"), col
    assert read(out / "all-reports-2026.csv")[0]["towns"] == "Springfield"          # the one raw value read: the record's town


def test_report_and_notice_links_are_http_only(tmp_path):
    ok = ev("1", source_url="https://example.org/a b")
    ok["raw"] = {"notice_urls": ["https://example.org/notice.pdf", "https://example.org/other"], "memo_pdf": "http://old.example/m.pdf"}
    bad = ev("2", source_url="javascript:alert(1)")
    bad["raw"] = {"notice_url": "file:///etc/passwd", "MoreInfo": "ftp://x/y"}
    out, _ = write(tmp_path, [ok, bad])
    rows = {r["record_id"]: r for r in read(out / "all-reports-2026.csv")}
    assert rows["1"]["report_url"] == "https://example.org/a%20b" and rows["1"]["notice_url"] == "https://example.org/notice.pdf"
    assert rows["2"]["report_url"] == "" and rows["2"]["notice_url"] == ""


def test_site_url_only_when_the_event_has_a_page_and_uses_the_encoded_id(tmp_path):
    a, b = ev("1"), ev("2")
    out, _ = write(tmp_path, [a, b], page_ids={a["event_id"]})
    rows = {r["record_id"]: r for r in read(out / "all-reports-2026.csv")}
    assert rows["1"]["site_url"] == "https://dirtywaterwatch.org/event/ma-massdep~3A1/"
    assert rows["2"]["site_url"] == "https://dirtywaterwatch.org/discharges/ma/2026/#ma-massdep~3A2"   # its archive row
    assert csv_export.encode_id("a:b/c~d é") == "a~3Ab~2Fc~7Ed~20~C3~A9"
    assert csv_export.encode_id("a:b/c~d é") + ".json" == X.event_file_name("a:b/c~d é")        # the export's file rule


def test_event_page_ids_follow_the_sites_rule():
    """site/src/lib/data.ts eventGetsPage (review 2026-11-03 P2-2): 90 days, active.json, a non-grey reason on a
    water, a water's unresolved flag; an old ongoing record without one of these has no page."""
    recent = ev("recent", "2026-09-01T00:00:00-04:00")
    day_91 = ev("day91", "2026-08-03T00:00:00-04:00")
    old = ev("old", "2025-01-01T00:00:00-05:00")
    old_ongoing = ev("ongoing", "2025-01-01T00:00:00-05:00", status="ongoing", ended_at=None)
    old_active = ev("active", "2025-01-01T00:00:00-05:00")
    old_unresolved = ev("unresolved", "2025-01-01T00:00:00-05:00")
    old_behind = ev("behind", "2025-01-01T00:00:00-05:00")
    old_grey = ev("grey", "2025-01-01T00:00:00-05:00")
    annual = ev("annual", "2026-10-01T00:00:00-04:00", event_type="annual_total", time_precision="year")
    month = ev("month", "2026-10-01T00:00:00-04:00", time_precision="month")
    reported_only = ev("reported", None, reported_at="2026-10-01T00:00:00-04:00", ended_at=None)
    waters = [{"slug": "w", "unresolved_events": [old_unresolved["event_id"]],
               "reasons": [{"event_id": old_behind["event_id"], "status": "yellow"},
                           {"event_id": old_grey["event_id"], "status": "grey"}]}]
    ids = csv_export.event_page_ids([recent, day_91, old, old_ongoing, old_active, old_unresolved, old_behind, old_grey,
                                     annual, month, reported_only], waters, {old_active["event_id"]}, as_of=AS_OF)
    assert ids == {e["event_id"] for e in (recent, old_active, old_unresolved, old_behind, reported_only)}


def test_an_event_with_no_discharger_id_goes_to_the_rows_holding_its_permit(tmp_path):
    e = ev("1", discharger_id=None, discharger_name=None)
    other = ev("2", discharger_id="not-in-the-registry", discharger_name="Elsewhere WWTF", npdes_permit="MA9999999")
    out, _ = write(tmp_path, [e, other])
    assert [r["record_id"] for r in read(out / "operator/ma-springfield-wsc.csv")] == ["1"]
    rows = {r["record_id"]: r for r in read(out / "all-reports-2026.csv")}
    assert rows["1"]["operator_id"] == "ma-springfield-wsc" and rows["1"]["operator"] == "Springfield Water and Sewer Commission"
    assert rows["2"]["operator_id"] == "not-in-the-registry" and rows["2"]["operator"] == "Elsewhere WWTF"
    assert not (out / "operator/ma-empty-operator.csv").exists()


def test_states_covered_get_a_file_even_with_no_reports_and_unknown_state_only_in_all_reports(tmp_path):
    nowhere = ev("1", npdes_permit=None, source_id="zz-feed", water_slugs=[], discharger_id=None)
    nowhere["event_id"] = "zz-feed:1"
    out, _ = write(tmp_path, [nowhere], states={"ma", "ct"})
    assert sorted(p.name for p in (out / "state").glob("*.csv")) == ["ct.csv", "ma.csv"]
    assert read(out / "state/ct.csv") == [] and read(out / "state/ma.csv") == []
    assert [r["record_id"] for r in read(out / "all-reports-2026.csv")] == ["1"]
    assert read(out / "all-reports-2026.csv")[0]["state"] == ""


def test_rebuild_replaces_the_files_it_owns_and_leaves_the_rest(tmp_path):
    out, _ = write(tmp_path, [ev("1")])
    (out / "water/gone-ma.csv").write_text("stale")
    (out / "README.txt").write_text("not ours")
    (out / "all-reports-2019.csv").write_text("stale year")
    (out / "all-reports.csv").write_text("stale single file")
    _, counts = write(tmp_path, [ev("1"), ev("2")])
    assert not (out / "water/gone-ma.csv").exists() and (out / "README.txt").read_text() == "not ours"
    assert not (out / "all-reports-2019.csv").exists() and not (out / "all-reports.csv").exists()
    assert len(read(out / "all-reports-2026.csv")) == 2 and counts["files"] == 4
    assert not (tmp_path / "csv.tmp").exists()


def test_all_reports_is_one_file_per_start_year_newest_year_first_undated_in_the_latest(tmp_path):
    y24, y25, y26 = ev("a24", "2024-03-01T00:00:00-05:00"), ev("a25", "2025-12-31T23:30:00-05:00"), ev("a26", "2026-01-01T00:30:00-05:00")
    y26b = ev("b26", "2026-10-30T00:00:00-04:00")
    undated = ev("none", None, ended_at=None, status="unknown", published_at=None)
    out, counts = write(tmp_path, [y24, y25, y26, y26b, undated])
    assert counts["all_reports"] == ["all-reports-2026.csv", "all-reports-2025.csv", "all-reports-2024.csv"]
    assert sorted(p.name for p in out.glob("*.csv")) == ["all-reports-2024.csv", "all-reports-2025.csv", "all-reports-2026.csv"]
    ids = lambda y: [r["record_id"] for r in read(out / f"all-reports-{y}.csv")]    # noqa: E731
    assert ids(2026) == ["b26", "a26", "none"] and ids(2025) == ["a25"] and ids(2024) == ["a24"]   # undated last: no time
    for y in (2024, 2025, 2026):
        assert header_of(out / f"all-reports-{y}.csv") == HEADER


def test_all_reports_with_no_dated_report_is_one_header_only_file_for_the_as_of_year(tmp_path):
    out, counts = write(tmp_path, [], as_of="2026-11-02T12:00:00Z")
    assert counts["all_reports"] == ["all-reports-2026.csv"]
    assert (out / "all-reports-2026.csv").read_bytes() == (",".join(HEADER) + "\r\n").encode()
    out, counts = write(tmp_path / "b", [ev("n", None, ended_at=None, status="unknown", published_at=None)], as_of="2027-01-05T00:00:00Z")
    assert counts["all_reports"] == ["all-reports-2027.csv"] and [r["record_id"] for r in read(out / "all-reports-2027.csv")] == ["n"]


def test_a_file_over_24_mib_is_split_by_year_and_logged(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(csv_export, "SPLIT_BYTES", 1)          # every file with reports in two or more years splits
    old, new, undated = ev("old", "2025-05-01T00:00:00-04:00"), ev("new", "2026-10-01T00:00:00-04:00"), ev("none", None, ended_at=None, published_at=None)
    only25 = ev("only25", "2025-06-01T00:00:00-04:00", water_slugs=[], discharger_id="ma-empty-operator", npdes_permit="MA0000001")
    waters = [{**WATERS[0], "events": [e["event_id"] for e in (old, new, undated)]}, WATERS[1]]
    out, counts = write(tmp_path, [old, new, undated, only25], waters=waters)
    assert not (out / "water/connecticut-river-ma.csv").exists()
    ids = lambda rel: [r["record_id"] for r in read(out / rel)]                 # noqa: E731
    assert ids("water/connecticut-river-ma-2026.csv") == ["new", "none"] and ids("water/connecticut-river-ma-2025.csv") == ["old"]
    assert ids("state/ma-2026.csv") == ["new", "none"] and ids("state/ma-2025.csv") == ["only25", "old"]
    assert not (out / "operator/ma-empty-operator-2025.csv").exists() and ids("operator/ma-empty-operator.csv") == ["only25"]  # one year: whole
    assert not (out / "water/mill-river-ma.csv").exists()                       # no reports, no file
    assert counts["split"] == ["water/connecticut-river-ma.csv", "operator/ma-springfield-wsc.csv", "state/ma.csv"]
    assert counts["water"] == 1 and counts["operator"] == 2 and counts["state"] == 1
    # all-reports: 2026 holds one month (October, and the undated report), so it stays whole; 2025's one quarter
    # (May and June) is split by month
    assert counts["all_reports"] == ["all-reports-2026.csv", "all-reports-2025-06.csv", "all-reports-2025-05.csv"]
    assert ids("all-reports-2026.csv") == ["new", "none"] and ids("all-reports-2025-06.csv") == ["only25"]
    # all-reports 3 (2026, 2025-06, 2025-05) + water 2 split + mill 1 + operator 2 split + empty operator 1 + state 2 split
    assert counts["files"] == len(list(out.rglob("*.csv"))) == 10               # mill-river-ma has no reports: no file
    logged = capsys.readouterr().out
    assert "water/connecticut-river-ma.csv" in logged and "written as" in logged


BIG = "x" * 4000          # an outlet name that makes one row about 4.7 KB; the other rows are under 1 KB


def all_reports_bodies(out: Path, names) -> bytes:
    """The rows of the named all-reports files joined in the order given, each file's header checked and dropped."""
    body = b""
    for n in names:
        header, rest = (out / n).read_bytes().split(b"\r\n", 1)
        assert header.decode() == ",".join(HEADER)
        body += rest
    return body


def test_a_large_year_is_split_by_quarter_and_a_large_quarter_by_month(tmp_path, monkeypatch, capsys):
    events = [ev("feb25", "2025-02-10T08:00:00-05:00"), ev("jul25", "2025-07-04T08:00:00-04:00", outfall_name=BIG),
              ev("aug25", "2025-08-01T08:00:00-04:00", outfall_name=BIG), ev("aug25b", "2025-08-20T08:00:00-04:00"),
              ev("nov25", "2025-11-30T08:00:00-05:00"), ev("mar26", "2026-03-01T08:00:00-05:00")]
    whole, _ = write(tmp_path / "whole", events)                    # the default limit: one file per year
    header = len(",".join(HEADER)) + 2
    monkeypatch.setattr(csv_export, "SPLIT_BYTES", header + 6000)   # 2025 and its third quarter pass it, a month does not
    out, counts = write(tmp_path / "split", events)
    parts25 = ["all-reports-2025-q4.csv", "all-reports-2025-08.csv", "all-reports-2025-07.csv", "all-reports-2025-q1.csv"]
    assert counts["all_reports"] == ["all-reports-2026.csv", *parts25]       # newest year first, then newest part first
    assert sorted(p.name for p in out.glob("all-reports*.csv")) == sorted(["all-reports-2026.csv", *parts25])
    assert not (out / "all-reports-2025.csv").exists() and not (out / "all-reports-2025-q3.csv").exists()
    ids = lambda n: [r["record_id"] for r in read(out / n)]                  # noqa: E731
    assert ids("all-reports-2025-q1.csv") == ["feb25"] and ids("all-reports-2025-07.csv") == ["jul25"]
    assert ids("all-reports-2025-08.csv") == ["aug25b", "aug25"] and ids("all-reports-2025-q4.csv") == ["nov25"]
    assert ids("all-reports-2026.csv") == ["mar26"]                         # a small year stays whole
    assert all(len((out / n).read_bytes()) <= csv_export.SPLIT_BYTES for n in counts["all_reports"])
    # the parts, newest first, hold the year's rows byte for byte: same header, nothing lost, nothing twice
    assert all_reports_bodies(out, parts25) == all_reports_bodies(whole, ["all-reports-2025.csv"])
    assert (out / "all-reports-2026.csv").read_bytes() == (whole / "all-reports-2026.csv").read_bytes()
    logged = capsys.readouterr().out
    assert "all-reports-2025.csv would be" in logged and "for q1, 07, 08, q4" in logged


def test_the_latest_years_parts_take_the_undated_reports_and_a_rebuild_never_leaves_both(tmp_path, monkeypatch):
    events = [ev("feb", "2026-02-10T08:00:00-05:00"), ev("apr", "2026-04-02T08:00:00-04:00", outfall_name=BIG),
              ev("may", "2026-05-02T08:00:00-04:00", outfall_name=BIG),
              ev("none", None, ended_at=None, status="unknown", published_at=None)]
    whole, _ = write(tmp_path, events)
    assert [p.name for p in whole.glob("all-reports*.csv")] == ["all-reports-2026.csv"]
    monkeypatch.setattr(csv_export, "SPLIT_BYTES", len(",".join(HEADER)) + 2 + 6000)
    out, counts = write(tmp_path, events)                           # the same folder, now split
    assert counts["all_reports"] == ["all-reports-2026-05.csv", "all-reports-2026-04.csv", "all-reports-2026-q1.csv"]
    assert sorted(p.name for p in out.glob("all-reports*.csv")) == sorted(counts["all_reports"])     # the year file is gone
    assert [r["record_id"] for r in read(out / "all-reports-2026-05.csv")] == ["may", "none"]       # the latest part
    rows = [r["record_id"] for n in counts["all_reports"] for r in read(out / n)]
    assert sorted(rows) == sorted(e["source_record_id"] for e in events) and len(rows) == len(set(rows))
    monkeypatch.setattr(csv_export, "SPLIT_BYTES", 24 * 1024 * 1024)
    write(tmp_path, events)                                         # and back: the parts are gone
    assert [p.name for p in out.glob("all-reports*.csv")] == ["all-reports-2026.csv"]


def test_a_year_or_quarter_with_one_month_of_reports_is_not_renamed(tmp_path, monkeypatch):
    monkeypatch.setattr(csv_export, "SPLIT_BYTES", 1)               # every file passes the limit
    out, counts = write(tmp_path, [ev("a", "2026-10-02T00:00:00-04:00"), ev("b", "2026-10-20T00:00:00-04:00"),
                                   ev("c", "2025-01-05T00:00:00-05:00"), ev("d", "2025-03-05T00:00:00-05:00"),
                                   ev("e", "2025-12-05T00:00:00-05:00")])
    # 2026: all in October, nothing to split; 2025: Q4 is one month and stays a quarter, Q1 splits by month
    assert counts["all_reports"] == ["all-reports-2026.csv", "all-reports-2025-q4.csv", "all-reports-2025-03.csv",
                                     "all-reports-2025-01.csv"]


def test_month_of_reads_the_start_else_the_sample_date():
    row = lambda started="", sampled="": [started if i == csv_export.STARTED else sampled if i == csv_export.SAMPLED else ""  # noqa: E731
                                          for i in range(len(csv_export.COLUMNS))]
    assert csv_export.month_of(row("2026-10-20T10:00:00-04:00")) == 10
    assert csv_export.month_of(row("", "2025-07-01")) == 7 and csv_export.month_of(row("2025-02", "2025-07-01")) == 2
    assert csv_export.month_of(row("2026-13-01")) is None and csv_export.month_of(row("2026")) is None
    assert csv_export.month_of(row()) is None and csv_export.month_of(row("2026-1-05")) is None


def test_a_failed_run_keeps_the_previous_files(tmp_path, monkeypatch):
    out, _ = write(tmp_path, [ev("1")])
    before = (out / "all-reports-2026.csv").read_bytes()
    real, calls = csv_export._write, []

    def flaky(path, rows):
        calls.append(path)
        if len(calls) == 3:
            raise OSError("disk full")
        real(path, rows)

    monkeypatch.setattr(csv_export, "_write", flaky)
    with pytest.raises(OSError):
        write(tmp_path, [ev("1"), ev("2")])
    assert (out / "all-reports-2026.csv").read_bytes() == before and not (tmp_path / "csv.tmp").exists()


def test_split_csvs_only_write_final_files(tmp_path, monkeypatch):
    monkeypatch.setattr(csv_export, "SPLIT_BYTES", 1)
    real, paths = csv_export._write, []

    def record(path, rows):
        paths.append(path.relative_to(tmp_path / "csv.tmp"))
        return real(path, rows)

    monkeypatch.setattr(csv_export, "_write", record)
    out, counts = write(tmp_path, [ev("old", "2025-05-01T00:00:00Z"), ev("new")])
    assert set(paths) == {p.relative_to(out) for p in out.rglob("*.csv")}
    assert len(paths) == counts["files"]


@pytest.mark.parametrize('kind', ['water', 'operator'])
def test_split_removes_whole_filename_colliding_with_earlier_year(tmp_path, monkeypatch, kind):
    monkeypatch.setattr(csv_export, 'SPLIT_BYTES', 1)
    waters = [{**WATERS[0], 'slug': slug} for slug in ('river', 'river-2026')]
    operators = [{**DISCHARGERS[0], 'id': did} for did in ('river', 'river-2026')]
    events = [ev(f'{slug}-{year}', f'{year}-05-01T00:00:00Z', water_slugs=[slug],
                 discharger_id=slug) for slug in ('river', 'river-2026') for year in (2025, 2026)]
    out, counts = write(tmp_path, events, waters=waters, dischargers=operators)
    folder = out / kind
    assert {p.name for p in folder.glob('*.csv')} == {
        'river-2025.csv', 'river-2026-2025.csv', 'river-2026-2026.csv'}
    for year in (2025, 2026):
        assert [r['record_id'] for r in read(folder / f'river-2026-{year}.csv')] == [f'river-2026-{year}']
    assert f'{kind}/river-2026.csv' in counts['split']


@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_split_threshold_uses_exact_utf8_csv_bytes(tmp_path, monkeypatch, offset):
    # Quoting, CRLF, multibyte text and formula protection all contribute to the size.
    rows = [ev("old", "2025-05-01T00:00:00Z", outfall_name='Rivière, "é"\r\nworks'),
            ev("new", outfall_name="=é")]
    out, _ = write(tmp_path / "whole", rows)
    original = (out / "state/ma.csv").read_bytes()
    monkeypatch.setattr(csv_export, "SPLIT_BYTES", len(original) + offset)
    other, counts = write(tmp_path / "threshold", rows)
    if offset < 0:
        assert "state/ma.csv" in counts["split"]
        header, *body = original.split(b"\r\n", 1)
        pieces = [(other / f"state/ma-{y}.csv").read_bytes() for y in (2026, 2025)]
        assert pieces[0] + pieces[1][len(header) + 2:] == original
    else:
        assert (other / "state/ma.csv").read_bytes() == original


def test_a_file_over_the_hosts_limit_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(csv_export, "MAX_FILE_BYTES", len(",".join(HEADER)) + 10)       # a header-only file fits
    _, counts = write(tmp_path, [ev("1")])
    assert "all-reports-2026.csv" in counts["oversize"] and "water/mill-river-ma.csv" not in counts["oversize"]


def test_source_names_are_the_sites_shortened_registry_name_else_the_authority_aside():
    feeds = [{"source_id": "ma-massdep", "registry_ids": ["r1", "r2"]}, {"source_id": "ny-x", "registry_ids": []}]
    registry = [{"id": "r1", "name": "MassDEP CSO API behind the portal (eeaonline.eea.state.ma.us/dep/CSOAPI/api/)"},
                {"id": "r2", "name": "Other"}]
    events = [ev("1"), ev("2", source_id="ny-x", authority="Kenmore (V) POSS (NY DEC Sewage Pollution Right to Know)")]
    assert csv_export.source_labels(events, feeds, registry) == {"ma-massdep": "MassDEP CSO API behind the portal",
                                                                 "ny-x": "NY DEC Sewage Pollution Right to Know"}


def test_the_export_writes_the_csvs_and_counts_them_in_meta():
    src = inspect.getsource(X.export)
    assert "write_csvs" in src and '"csv_files": csv_files' in src and "OUT_DIR / \"csv\"" in src
    assert src.index("write_csvs") < src.index('"csv_files": csv_files') < src.index('write_compact(OUT_DIR / "meta.json"')
    assert src.index('write_compact(water_dir / f"{slug}.json"') < src.index("write_csvs")   # after the per-water files


def test_historical_sample_keeps_its_year_and_archive_link_without_an_advisory_start(tmp_path):
    sample = ev("sample", started=None, ended_at=None, published_at=None, reported_at=None,
                source_updated_at=None, sampled_at="2025-06-09", event_type="hab_advisory", status="unknown",
                fetched_at="2026-11-09T12:00:00Z")
    public = X.public_event(sample)
    assert public["sampled_at"] == "2025-06-09" and public["started_at"] is None
    assert X.index_obj(public)["sampled_at"] == "2025-06-09"
    assert X.time_key(public) == csv_export.time_key(public)
    out, _ = write(tmp_path, [public], as_of="2026-11-09T12:00:00Z")
    rows = read(out / "all-reports-2025.csv")
    assert not (out / "all-reports-2026.csv").exists()
    assert rows[0]["started_at"] == rows[0]["ended_at"] == ""
    assert rows[0]["sampled_at"] == "2025-06-09" and rows[0]["end_reported"] == "false"
    assert "/discharges/ma/2025/" in rows[0]["site_url"]
    assert not csv_export.event_gets_page(public, csv_export.page_context([], as_of="2026-11-09T12:00:00Z"))


def test_observed_sample_advisory_end_is_not_exported_as_agency_reported_end(tmp_path):
    sample = ev("observed", started="2026-06-12T16:00:00Z", ended_at="2026-06-19T16:00:00Z",
                sampled_at="2026-06-08", time_precision="poll", raw={"ended_at_precision": "poll"},
                event_type="hab_advisory", status="advisory_lifted", published_at=None)
    out, _ = write(tmp_path, [sample])
    row = read(out / "all-reports-2026.csv")[0]
    assert row["ended_at"] == "2026-06-19T16:00:00Z" and row["end_reported"] == "false"
    assert row["time_precision"] == row["ended_at_precision"] == "poll"


@pytest.mark.parametrize("source,raw", [
    ("pa-erie-beaches", {"end_basis": "the next sample's collection date at this beach"}),
    ("ny-parks-beaches", {"_ended_at_basis": "date of the next sample row, which reads Reopened / Clear after resample"}),
    ("ny-parks-beaches", {"_ended_at_basis": "Date_sampled of the next status shown (Open / Clear after resample)"}),
    ("ny-parks-beaches", {"_ended_at_basis": "first poll showing another status"}),
])
def test_sample_date_ends_without_sampled_at_are_not_reported(tmp_path, source, raw):
    # These ingesters store observation dates in the legacy start/end fields at day precision.
    sample = ev("sample-date", source_id=source, event_type="beach_advisory", status="advisory_lifted",
                started="2026-07-01T00:00:00-04:00", ended_at="2026-07-02T00:00:00-04:00",
                time_precision="day", raw=raw)
    out, _ = write(tmp_path, [sample])
    row = read(out / "all-reports-2026.csv")[0]
    assert row["ended_at"] == sample["ended_at"] and row["end_reported"] == "false"
    assert row["end_estimate_at"] == row["end_estimate_basis"] == ""
    assert row["time_precision"] == row["ended_at_precision"] == "day"


def test_an_operators_notice_volume_fills_its_own_columns(tmp_path):
    linked = [{"event_id": "ma-holyoke-everbridge:m1:1", "volume_gal": 225192, "published_at": "2026-10-20T15:05:00Z"}]
    a, b = ev("1", volume_gal=None, volume_text=None), ev("2")
    a["linked_notices"] = b["linked_notices"] = linked          # the public record's field (export.build.public_record)
    out, _ = write(tmp_path, [a, b])
    rows = {r["record_id"]: r for r in read(out / "all-reports-2026.csv")}
    assert (rows["1"]["volume_gal"], rows["1"]["notice_volume_gal"], rows["1"]["notice_record_id"]) == \
        ("", "225192", "ma-holyoke-everbridge:m1:1")
    assert rows["2"]["notice_volume_gal"] == "" and rows["2"]["volume_gal"] == "35500000"   # its own volume first


METHOD = ("The estimated volume is calculated by taking the total overflow volume for the last 3 years and dividing "
          "by the total number of overflow event for the last 3 years.")


def test_an_operators_average_per_overflow_fills_its_own_columns_never_a_volume(tmp_path):
    """2026-12-30: the operator's average per overflow (detail.average_volume, or a linked notice's) goes to the three
    average_volume columns, appended last; never to volume_gal or notice_volume_gal."""
    av = {"gallons": 190186, "text": "190,186", "years": 3, "method": METHOD}
    own = ev("own", source_id="ma-holyoke-everbridge", volume_gal=None, volume_text=None)
    own["detail"] = {"average_volume": av}                     # the public record's field (export.detail)
    mapped = ev("map", source_id="ma-springfield-aquasight", volume_gal=None, volume_text=None)
    mapped["detail"] = {"average_volume": {"gallons": 2009573, "text": "2,009,573 gallons", "years": 3,
                                           "note": "the map's three-year average"}}
    portal = ev("portal", volume_gal=None, volume_text=None)
    portal["linked_notices"] = [
        {"event_id": "ma-holyoke-everbridge:m1:1", "volume_gal": None, "outfall_id": "CSO 018",
         "average_volume": {"gallons": 294889, "years": 3, "method": METHOD}},
        {"event_id": "ma-holyoke-everbridge:m2:1", "volume_gal": None, "outfall_id": "CSO 018_1",
         "average_volume": {"gallons": 419050, "years": 3, "method": METHOD}}]
    plain = ev("plain")
    out, _ = write(tmp_path, [own, mapped, portal, plain])
    path = out / "all-reports-2026.csv"
    assert header_of(path)[-3:] == ["average_volume_gal", "average_volume_years", "average_volume_method"]
    rows = {r["record_id"]: r for r in read(path)}
    r = rows["own"]
    assert (r["volume_gal"], r["notice_volume_gal"]) == ("", "")
    assert (r["average_volume_gal"], r["average_volume_years"], r["average_volume_method"]) == ("190186", "3", METHOD)
    assert rows["map"]["average_volume_gal"] == "2009573" and \
        rows["map"]["average_volume_method"] == "the map's three-year average"           # our note when no method
    p = rows["portal"]
    assert (p["volume_gal"], p["notice_volume_gal"], p["average_volume_gal"]) == ("", "", "419050")   # the latest
    assert p["notice_record_id"] == "ma-holyoke-everbridge:m2:1"
    assert rows["plain"]["average_volume_gal"] == rows["plain"]["average_volume_method"] == ""


def test_operator_coordinate_basis_in_download(tmp_path):
    e = ev("operator-point")
    e.update(place_tier=1, place_method="operator_coordinates", place_precision_m=None,
             place_basis="Location: the operator's coordinates in the report, which we converted.",
             lat=29.802886073224176, lon=-95.47902970511512)
    out, _ = write(tmp_path, [e])
    r = read(out / "all-reports-2026.csv")[0]
    assert r["place_tier"] == "1" and r["place_method"] == "operator_coordinates"
    assert r["place_precision_m"] == "" and r["place_basis"] == e["place_basis"]
    assert r["lat"] == "29.80289" and r["lon"] == "-95.47903"


def test_a_report_is_filed_by_the_date_the_pages_use():
    """The start, else the time reported to the source, else the time published, else the sample date (the site's
    eventDate): a record with no start sits in the year its page gives it."""
    def row(**cells):
        r = [""] * len(csv_export.COLUMNS)
        for k, v in cells.items():
            r[csv_export.COLUMNS.index(k)] = v
        return r
    assert csv_export.year_of(row(started_at="2026-01-02T00:00:00-05:00", reported_at="2009-05-01")) == "2026"
    assert csv_export.year_of(row(reported_at="2009-05-01T08:00:00-05:00", published_at="2017-01-01")) == "2009"
    assert csv_export.year_of(row(published_at="2017-03-04", sampled_at="2016-12-30")) == "2017"
    assert csv_export.year_of(row(sampled_at="2016-12-30", source_updated_at="2026-01-01")) == "2016"
    assert csv_export.year_of(row(source_updated_at="2024-11-25T22:03:57-05:00")) == "2024"
    assert csv_export.year_of(row()) is None
    assert csv_export.month_of(row(reported_at="2009-05-01T08:00:00-05:00")) == 5
    assert csv_export.FILING == tuple(csv_export.COLUMNS.index(k) for k in
                                      ("started_at", "reported_at", "published_at", "sampled_at", "source_updated_at"))


def test_a_record_with_no_start_is_in_its_reported_years_files_once(tmp_path, monkeypatch):
    monkeypatch.setattr(csv_export, "SPLIT_BYTES", 1)               # the state file splits by year
    old = ev("old", None, ended_at=None, status="unknown", reported_at="2009-06-01T09:00:00-04:00")
    new = ev("new", "2026-10-02T00:00:00-04:00")
    mid = ev("mid", "2017-04-02T00:00:00-04:00")
    out, counts = write(tmp_path, [old, new, mid])
    state = sorted(p.name for p in (out / "state").glob("ma*.csv"))
    assert state == ["ma-2009.csv", "ma-2017.csv", "ma-2026.csv"]
    assert [r["record_id"] for r in read(out / "state" / "ma-2009.csv")] == ["old"]
    assert [r["record_id"] for r in read(out / "state" / "ma-2026.csv")] == ["new"]
    assert counts["all_reports"] == ["all-reports-2026.csv", "all-reports-2017.csv", "all-reports-2009.csv"]
    # every record in one year file of each kind, none lost
    seen = [r["record_id"] for p in out.glob("all-reports-*.csv") for r in read(p)]
    assert sorted(seen) == ["mid", "new", "old"]
