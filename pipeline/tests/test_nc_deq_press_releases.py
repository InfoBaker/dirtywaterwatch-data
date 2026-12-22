"""North Carolina DEQ's press releases about farm animal-waste releases (ingest/nc_deq_press_releases.py), on the
department's own pages as saved on 2026-12-21 (list pages 0 and 1, the ten releases about seven events, and two
releases that are not kept), with telephone numbers and e-mail addresses replaced by dummies. No network."""
from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ingest import nc_deq_press_releases as N

FIX = Path(__file__).resolve().parent / "fixtures" / "nc_deq_press_releases"
AT = "2026-12-21T20:00:00Z"
PR = "https://www.deq.nc.gov/news/press-releases/"
NEUSE = PR + "2023/09/08/deq-monitoring-fish-kill-neuse-river"
BIOGAS = PR + "2020/12/22/state-seeks-public-feedback-swine-biogas-permit-requests-public-meeting-scheduled-january-26"
CRAVEN = PR + "2024/05/01/animal-waste-spill-impacting-stream-craven-county"
CRAVEN_LIFT = PR + "2024/05/14/swift-creek-advisory-lifted-craven-county"
DUPLIN = PR + "2025/02/18/deq-responds-animal-waste-spill-duplin-county"
JONES = PR + "2020/12/23/state-investigating-release-hog-waste-lagoon-failure-jones-county"
JONES_NOV = PR + "2021/01/13/division-water-resources-issues-notice-violation-dc-mills-farms-inc"


def page_of(url: str) -> str:
    m = re.search(r"/press-releases/(\d{4})/(\d{2})/(\d{2})/(.*)", url)
    name = f"{m.group(1)}-{m.group(2)}-{m.group(3)}-{m.group(4)}"[:70] + ".html"
    return (FIX / name).read_text(encoding="utf-8")


def lists() -> dict:
    return {n: (FIX / f"list-{n}.html").read_text(encoding="utf-8") for n in N.LIST_PAGES}


def read_all(state=None, known=None, extra=(NEUSE, BIOGAS), runs=3):
    state = {} if state is None else state
    known = (N.known_urls() if known is None else known) + list(extra)
    for k in range(runs):
        N.run(state, lists(), page_of, f"2026-12-21T{20 + k}:00:00Z", known)
    return state


@pytest.fixture(scope="module")
def all_records():
    state = read_all()
    recs, not_kept = N.records(state, AT)
    return {r["source_url"]: r for r in recs}, not_kept, state


# ---------------------------------------------------------------- the pages

def test_the_list_page_gives_ten_releases_with_address_date_title_and_teaser():
    rows = N.parse_list(lists()[0])
    assert len(rows) == 10
    assert rows[0]["url"] == PR + "2026/12/21/fisheries-ask-public-report-cold-stunned-trout"
    assert rows[0]["date"] == "2026-12-21" and rows[0]["title"] == "Fisheries ask public to report cold stunned trout"
    assert rows[0]["teaser"].startswith("The NC Department of Environmental Quality")
    assert all(r["url"].startswith(PR) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["date"]) for r in rows)


def test_a_release_page_gives_its_title_day_dateline_and_text():
    f = N.parse_release(page_of(DUPLIN), DUPLIN)
    assert f["title"] == "DEQ responds to animal waste spill in Duplin County"
    assert f["published"] == "2025-02-18" and f["city"] == "Raleigh" and f["dateline_date"] == "Feb 18, 2025"
    assert "an estimated 84,000 gallons" in f["text"] and "Contact" not in f["text"]


# ---------------------------------------------------------------- the records

def test_ten_releases_make_seven_records(all_records):
    recs, not_kept, state = all_records
    assert len(recs) == 7
    assert sum(len(r["raw"]["notices"]) for r in recs.values()) == 10
    assert not_kept == {"a fish kill from low oxygen": 1, "a permit, rule or meeting notice": 1}
    assert all(r["event_type"] == "farm_release" and r["farm"]["record_kind"] == "agency_record" for r in recs.values())
    assert all(r["lat"] is None and r["lon"] is None for r in recs.values())
    assert all("143-215.10C(h)" in r["raw"]["record_basis"] for r in recs.values())


def test_a_release_with_gallons_and_a_named_tributary(all_records):
    r = all_records[0][DUPLIN]
    assert r["event_id"] == f"{N.SOURCE_ID}:2025-02-18-deq-responds-animal-waste-spill-duplin-county"
    assert r["farm"]["quantity_as_written"] == "an estimated 84,000 gallons" and r["volume_gal"] == 84000
    assert r["estimate_flag"] == "estimated" and r["volume_text"] == "an estimated 84,000 gallons"
    assert r["farm"]["water_reached"] == "yes" and r["raw"]["reached_water"] is True
    assert r["waterbody_text"] == "unnamed tributary of Doctors Creek"
    assert r["farm"]["facility_as_written"] == "Murphy Brown LLC Farm 6703 & 6704"
    assert r["raw"]["permit"] == "AWS310397" and r["raw"]["county"] == "Duplin County"
    assert r["raw"]["waters_named"] == ["Doctors Creek", "unnamed tributary of Doctors Creek", "Northeast Cape Fear River"]
    # the release states the days: "began early on Saturday, Feb. 15, and continued until early Sunday, Feb. 16"
    assert (r["started_at"], r["ended_at"], r["time_precision"]) == ("2025-02-15", "2025-02-16", "day")
    # the release says nothing of when DEQ was told: the publication day is published_at only
    assert r["status"] == "ended" and r["reported_at"] is None and r["published_at"] == "2025-02-18"
    assert r["farm"]["animal"] == "not stated"


def test_the_advisory_and_its_lifting_are_one_record_in_deqs_window(all_records):
    from build import status as S
    r = all_records[0][CRAVEN]
    assert r["status"] == "advisory_lifted" and r["waterbody_text"] == "Swift Creek"
    assert r["advice_text"].startswith("The public is advised to avoid fishing and recreational activity")
    assert "Residents are advised to avoid contact with the water (fishing and recreational activity) in Swift Creek " \
           "from Honolulu Road to Highway 118 west of Vanceboro." in r["advice_text"]
    # the lifting release says "The spill was discovered on April 30."
    assert r["started_at"] == "2024-04-30" and r["raw"]["started_basis"] == "discovered"
    assert r["raw"]["started_basis_note"] == "the day the release says the release was discovered"
    assert [N.started_word(w) for w in ("The spill happened on May 3", "The breach started on May 3",
                                         "The release occurred on May 3")] == ["occurred", "began", "occurred"]
    assert r["published_at"] == "2024-05-01" and r["ended_at"] == "2024-05-14" and r["raw"]["advice_published"] == "2024-05-01"
    assert r["raw"]["lifted_by"]["url"] == CRAVEN_LIFT and r["raw"]["ended_at_precision"] == "day"
    assert [(n["date"], n["kind"]) for n in r["raw"]["notices"]] == [("2024-05-01", "report"), ("2024-05-14", "lift")]
    # the lifting release writes the permit AWS25006: the tie is the operation's name and county
    assert r["raw"]["notices"][1]["tied_by"] == "the operation's name (St. John Farm) and county (Craven County)"
    assert r["raw"]["permits"] == ["AWS250006", "AWS25006"]
    ivs = S.event_intervals(r, "NC", datetime(2024, 6, 1, tzinfo=timezone.utc))
    # DEQ's window only: red from the advice's publication day to the end of the lifting release's day, nothing after
    coloured = [(iv["start"], iv["end"], iv["color"]) for iv in ivs if iv["color"] != "grey"]
    assert coloured == [(datetime(2024, 5, 1, 4, tzinfo=timezone.utc), datetime(2024, 5, 15, 4, tzinfo=timezone.utc),
                         "red")]
    red = [iv for iv in ivs if iv["color"] == "red"]
    assert red[0]["rule"] == "advisory_active" and red[0]["category"] == "farm"
    assert red[0]["rule_applied"]["rule"] == "red.authority_advisory"


def test_the_advisory_before_its_lifting_is_read_stands_on_the_list_and_ages_out_after_it():
    from build import status as S
    state = {}
    N.run(state, lists(), page_of, "2024-05-02T12:00:00Z", [CRAVEN])
    state["seen_on_list"][CRAVEN] = "2024-05-02T12:00:00Z"            # the list then held the advisory's release
    recs, _ = N.records(state, "2024-05-02T12:00:00Z")
    r = recs[0]
    assert r["status"] == "advisory_active" and r["ended_at"] is None
    assert r["raw"]["_last_seen_in_source"] == "2024-05-02T12:00:00Z"
    assert "still holds the advisory's release" in r["raw"]["confirmed_by"]
    red = [iv for iv in S.event_intervals(r, "NC", datetime(2024, 5, 10, tzinfo=timezone.utc)) if iv["color"] == "red"]
    assert red and red[0]["start"] == datetime(2024, 5, 1, 4, tzinfo=timezone.utc)
    later = [iv for iv in S.event_intervals(r, "NC", datetime(2024, 6, 30, tzinfo=timezone.utc)) if iv["color"] == "red"]
    assert later and later[0]["end"] == datetime(2024, 5, 16, 12, tzinfo=timezone.utc)     # 14 days after the read


def test_a_notice_of_violation_joins_the_earlier_events_record(all_records):
    recs = all_records[0]
    r = recs[JONES]
    assert JONES_NOV not in recs
    assert [(n["date"], n["kind"]) for n in r["raw"]["notices"]] == [("2020-12-23", "report"), ("2021-01-13", "violation")]
    assert r["raw"]["notices"][1]["tied_by"] == "the operation's name (DC Mills Farms, Inc.) and county (Jones County)"
    assert r["source_updated_at"] == "2021-01-13" and r["published_at"] == "2020-12-23"
    assert r["waterbody_text"] == "Tuckahoe Creek" and r["farm"]["animal"] == "swine"
    assert r["farm"]["quantity_as_written"] == "approximately one million gallons" and r["volume_gal"] is None
    assert r["raw"]["general_permits"] == ["AWG100000"] and r["raw"]["permit"] is None
    # B&L Farms names the same general permit: never tied to DC Mills
    bl = recs[PR + "2020/07/16/division-water-resources-issues-notice-violation-bl-farms"]
    assert [n["kind"] for n in bl["raw"]["notices"]] == ["violation", "penalty"]
    assert bl["raw"]["county"] == "Sampson County" and bl["farm"]["quantity_as_written"] == "an estimated three million gallons"


def test_jones_county_starts_on_the_day_deq_states_and_is_reported_when_dwr_was_told(all_records):
    """The live row printed "Dec 23 '20" (the publication) as "reported" and gave no start, though DEQ states the day:
    "DWR was notified on December 21, 2020" (Dec 23 release) and "related to a December 21 animal waste lagoon
    failure" (the Jan 13, 2021 notice of violation)."""
    r = all_records[0][JONES]
    assert r["started_at"] == "2020-12-21" and r["raw"]["start_words"] == "a December 21 animal waste lagoon failure"
    assert r["raw"]["started_basis"] == "occurred"
    assert r["raw"]["started_basis_note"] == "the day the release gives as the date of the release"
    assert r["reported_at"] == "2020-12-21" and r["raw"]["reported_words"] == "DWR was notified on December 21, 2020"
    assert r["published_at"] == "2020-12-23" and r["time_precision"] == "day"


def test_b_and_l_farms_starts_june_12_and_reached_a_tributary_and_wetlands(all_records):
    """The live row was dated Jul 16 '20 (the notice's publication) with no start and "not stated" for water; DEQ's
    notice says "related to a June 12 animal waste lagoon breach" and "spreading from the lagoon into farms,
    wetlands, and into an unnamed tributary in the Cape Fear River Basin"."""
    bl = all_records[0][PR + "2020/07/16/division-water-resources-issues-notice-violation-bl-farms"]
    assert bl["started_at"] == "2020-06-12" and bl["raw"]["start_words"] == "a June 12 animal waste lagoon breach"
    assert bl["reported_at"] is None and bl["published_at"] == "2020-07-16" and "reported_words" not in bl["raw"]
    assert bl["farm"]["water_reached"] == "yes"
    assert "spreading from the lagoon into farms, wetlands, and into an unnamed tributary in the Cape Fear River " \
           "Basin" in bl["farm"]["water_reached_words"]


@pytest.mark.parametrize("text, published, start", [
    ("issued a notice related to a June 12 animal waste lagoon breach.", "2020-07-16", "2020-06-12"),
    ("This is in response to the June 12 animal waste lagoon breach, which released waste.", "2020-09-28", "2020-06-12"),
    ("related to a December 21 animal waste lagoon failure.", "2021-01-13", "2020-12-21"),    # the December before
    ("after a June 12 inspection of the spill.", "2020-07-16", None),                          # the inspection's day
    ("related to a July 20 animal waste lagoon breach.", "2020-07-16", None),                  # after publication
])
def test_the_releases_own_date_before_the_event_noun_is_a_start(text, published, start):
    assert N.dates_of(text, published).get("started") == start


@pytest.mark.parametrize("text, published, told", [
    ("DWR was notified on December 21, 2020 and immediately conducted an on-site inspection.", "2020-12-23",
     "2020-12-21"),
    ("DWR was notified Friday evening of a recirculation pipe failure.", "2023-01-28", None),     # a weekday only
    ("The farm notified neighbors on December 21, 2020.", "2020-12-23", None),                   # not the agency
])
def test_reported_at_only_where_the_release_says_when_the_agency_was_told(text, published, told):
    assert N.dates_of(text, published).get("notified") == told


def test_a_date_that_is_not_plainly_the_releases_own_and_a_month_day_without_a_year_read_no_start(all_records):
    recs = all_records[0]
    wo = recs[PR + "2022/12/05/dwr-issues-penalties-permit-violations-white-oak-farms"]
    # "responded to a biogas digester cover rupture on May 30, 2022": the day DEQ responded as much as the rupture's
    assert wo["started_at"] is None and "start_words" not in wo["raw"]
    assert "rupture on May 30, 2022" in wo["raw"]["release_texts"][wo["source_url"]]
    assert wo["ended_at"] is None and wo["raw"]["permit"] == "AWI960067" and wo["volume_gal"] == 806868
    bladen = recs[PR + "2023/01/28/state-investigating-release-hog-waste-lagoon-bladen-county"]
    assert bladen["started_at"] is None and bladen["farm"]["water_reached"] == "yes" and bladen["waterbody_text"] is None
    lincoln = recs[PR + "2023/06/08/deq-responding-discharge-event-lincoln-county"]
    assert lincoln["farm"]["animal"] == "cattle" and lincoln["farm"]["facility_as_written"] == "Gar-Mac Dairy of Crouse"
    assert lincoln["started_at"] is None and lincoln["status"] == "unknown" and lincoln["advice_text"] is None


def test_a_weekday_that_disagrees_with_the_date_reads_no_day():
    assert "started" not in N.dates_of("The spill began early on Friday, Feb. 15, and continued until early Sunday, "
                                       "Feb. 16.", "2025-02-18")
    assert "started" not in N.dates_of("The spill began on Saturday, Feb. 15.", "2025-02-14")   # after the publication


def test_releases_that_are_not_about_a_farm_release_are_not_kept(all_records):
    state = all_records[2]
    assert state["releases"][NEUSE]["kept"] is False
    assert state["releases"][NEUSE]["reason"] == "a fish kill from low oxygen"
    assert state["releases"][BIOGAS]["reason"] == "a permit, rule or meeting notice"
    assert N.is_farm_release("State awards $5 million in grants", "Grants for farms.") == \
        (False, "a grant or funding notice")


def test_no_tie_without_a_permit_or_a_name_and_county():
    a = {"facts": {"permits": [], "operation": None, "county": "Duplin County"}}
    b = {"facts": {"permits": [], "operation": None, "county": "Duplin County"}}
    assert N.ties(a, b) is None
    c = {"facts": {"permits": [], "operation": "Example Farm", "county": "Wayne County"}}
    d = {"facts": {"permits": [], "operation": "Example Farms, Inc.", "county": "Duplin County"}}
    assert N.ties(c, d) is None
    assert N.ties(c, dict(d, facts=dict(d["facts"], county="Wayne County"))).startswith("the operation's name")


# ---------------------------------------------------------------- the budget, failures and layout

def test_a_run_reads_two_list_pages_and_at_most_five_releases_oldest_known_first():
    state = {}
    asked = []

    def fetch(u):
        asked.append(u)
        return page_of(u)
    st = N.run(state, lists(), fetch, AT, N.known_urls())
    assert st["list_pages_read"] == 2 and st["pages_read"] == 5 and len(asked) == 5
    assert asked == N.known_urls()[:5]
    st2 = N.run(state, lists(), fetch, "2026-12-21T21:00:00Z", N.known_urls())
    assert st2["pages_read"] == 5 and len(asked) == 10
    st3 = N.run(state, lists(), fetch, "2026-12-21T22:00:00Z", N.known_urls())
    assert st3["pages_read"] == 0 and len(asked) == 10                       # each release is read once


def test_a_list_candidate_is_read_before_the_known_backlog():
    page = lists()[0].replace("The NC Department of Environmental Quality’s Division of Marine Fisheries (DMF) wants",
                              "An animal waste lagoon breach reached a creek; DMF wants", 1)
    to = N.to_read({}, N.parse_list(page), N.known_urls(), AT, N.PAGE_BUDGET)
    assert to[0] == PR + "2026/12/21/fisheries-ask-public-report-cold-stunned-trout" and len(to) == 5


def test_a_failed_release_page_is_counted_and_tried_again_and_keeps_what_was_read():
    state = read_all(extra=())
    before, _ = N.records(state, AT)
    state["releases"][NEUSE] = {"url": NEUSE, "failures": 0}

    def bad(u):
        raise ValueError("the release page has no title or body")
    st = N.run(state, lists(), bad, "2026-12-22T00:00:00Z", N.known_urls() + [NEUSE])
    assert st["pages_failed"] == 1 and state["releases"][NEUSE]["failures"] == 1
    assert any(e.startswith("release 2023-09-08") for e in st["errors"])
    after, _ = N.records(state, "2026-12-22T00:00:00Z")
    assert [r["event_id"] for r in after] == [r["event_id"] for r in before]
    st = N.run(state, lists(), page_of, "2026-12-22T01:00:00Z", N.known_urls() + [NEUSE])
    assert st["pages_read"] == 1 and state["releases"][NEUSE]["reason"] == "a fish kill from low oxygen"


def test_a_changed_layout_fails_the_read_and_never_deletes_saved_records(tmp_path):
    state_path, out = tmp_path / "state.json", tmp_path / "events.json"
    state = read_all(extra=())
    state_path.write_text(json.dumps(state))
    recs, _ = N.records(state, AT)
    out.write_text(json.dumps({"source_id": N.SOURCE_ID, "ok": True, "records": recs, "meta": {}}))
    changed = tmp_path / "list.html"
    changed.write_text(lists()[0].replace('<div class="views-row">', '<article class="teaser">'))
    page = tmp_path / "release.html"
    page.write_text(page_of(NEUSE).replace("field--name-body", "field--name-content"))
    rc = N.main(["--at", "2026-12-22T00:00:00Z", "--state", str(state_path), "--out", str(out),
                 "--list-file", f"0={changed}", "--list-file", f"1={changed}", "--release-file", f"{NEUSE}={page}",
                 "--known", str(tmp_path / "none.json")])
    saved = json.loads(out.read_text())
    assert rc == 1 and saved["ok"] is False
    assert [r["event_id"] for r in saved["records"]] == [r["event_id"] for r in recs]
    assert any("list page 0" in e for e in saved["meta"]["errors"])
    kept = json.loads(state_path.read_text())
    assert sum(1 for r in kept["releases"].values() if r.get("kept")) == 10


def test_a_run_through_main_on_saved_pages_writes_the_records(tmp_path):
    state_path, out = tmp_path / "state.json", tmp_path / "events.json"
    args = ["--state", str(state_path), "--out", str(out)]
    for n in N.LIST_PAGES:
        args += ["--list-file", f"{n}={FIX / f'list-{n}.html'}"]
    for u in N.known_urls():
        p = tmp_path / (u.rsplit("/", 1)[1] + ".html")
        p.write_text(page_of(u))
        args += ["--release-file", f"{u}={p}"]
    for k in range(2):
        assert N.main(["--at", f"2026-12-21T2{k}:00:00Z"] + args) == 0
    saved = json.loads(out.read_text())
    assert saved["ok"] is True and len(saved["records"]) == 7
    assert saved["meta"]["releases_kept"] == 10 and saved["meta"]["known_unread"] == 0


def test_the_known_list_holds_the_ten_releases_by_address_and_day():
    doc = json.loads(N.KNOWN_FILE.read_text())
    assert doc["source_id"] == N.SOURCE_ID and len(doc["releases"]) == 10
    assert all(r["published"] == N.published_of(r["url"]) for r in doc["releases"])


def test_saved_pages_carry_only_dummy_telephone_numbers_and_addresses():
    """Every representation: separated (919-707-0000, (919) 707-0000, +1-919-707-0000), run together (9197070000)
    in a tel: link or in the text, and every e-mail address, plain or URL-encoded."""
    area = r"(?:919|252|336|704|743|828|910|980|984)"
    for p in FIX.glob("*.html"):
        t = p.read_text(encoding="utf-8")
        mails = re.findall(r"[\w.+-]+(?:@|%40|%2540)[A-Za-z][\w-]*(?:\.[A-Za-z][\w-]*)+", t)
        assert all(m.endswith("example.org") for m in mails), (p.name, mails)
        for m in re.finditer(r"tel:([^\"'<>]+)", t):
            assert re.sub(r"\D", "", m.group(1)).startswith("91955501"), (p.name, m.group(0))
        for m in re.finditer(r"(?<![\d.])(?:\+?1[\s.-]?)?\(?(\d{3})\)?[\s.-]?(\d{3})[\s.-]?(\d{4})(?![\d.])", t):
            if re.fullmatch(area, m.group(1)) or re.search(r"[()\-]", m.group(0)):
                assert m.group(1) + m.group(2) + m.group(3)[:2] == "91955501", (p.name, m.group(0))


# ---------------------------------------------------------------- cases on invented releases

def rel(day: str, slug: str, title: str, text: str) -> dict:
    url = f"{PR}{day.replace('-', '/')}/{slug}"
    return {"url": url, "title": title, "published": day, "city": "Raleigh", "dateline_date": day, "text": text}


def state_of(*rels) -> dict:
    out = {"releases": {}}
    for r in rels:
        kept, reason = N.is_farm_release(r["title"], r["text"])
        out["releases"][r["url"]] = {"url": r["url"], "fields": r, "read_at": AT, "kept": kept, "reason": reason}
    return out


def test_two_spills_at_one_farm_a_year_apart_are_two_records():
    a = rel("2024-03-04", "spill-a", "DEQ responds to animal waste spill in Duplin County",
            "A spill of an estimated 5,000 gallons of animal waste from Example Farm (Permit AWS123456) in Duplin "
            "County began on March 2, 2024 and reached Example Creek.")
    b = rel("2025-04-10", "spill-b", "DEQ responds to animal waste spill in Duplin County",
            "A spill of an estimated 9,000 gallons of animal waste from Example Farm (Permit AWS123456) in Duplin "
            "County began on April 8, 2025 and reached Sample Creek.")
    recs, _ = N.records(state_of(a, b), AT)
    assert len(recs) == 2 and {r["waterbody_text"] for r in recs} == {"Example Creek", "Sample Creek"}


def test_a_later_release_without_a_date_joins_within_180_days_and_not_after():
    a = rel("2024-03-04", "spill-a", "DEQ responds to animal waste spill in Duplin County",
            "A spill of animal waste from Example Farm (Permit AWS123456) in Duplin County reached Example Creek.")
    near = rel("2024-06-01", "nov", "DWR issues Notice of Violation to Example Farm",
               "DWR issued a notice of violation to Example Farm (Permit AWS123456) for the animal waste discharge.")
    far = rel("2025-06-01", "penalty", "DWR issues penalty to Example Farm",
              "DWR assessed a penalty on Example Farm (Permit AWS123456) for the animal waste discharge.")
    recs, _ = N.records(state_of(a, near, far), AT)
    assert sorted(len(r["raw"]["notices"]) for r in recs) == [1, 2]


@pytest.mark.parametrize("title, text", [
    ("DEQ responds to lagoon discharge", "A city sewage lagoon discharged wastewater into Example Creek."),
    ("DEQ inspects Example Farm", "No animal waste spill occurred at Example Farm in Duplin County."),
    ("DEQ reminds operators", "If a lagoon overflows, animal waste could reach Example Creek; operators should act "
                              "to prevent a spill."),
])
def test_a_release_not_affirming_a_farm_animal_waste_release_is_not_kept(title, text):
    assert N.is_farm_release(title, text * 3) == (False, "no farm animal-waste release named")


def test_advice_opens_only_on_public_advice_to_avoid_a_named_water():
    assert N.advice_of("Farmers are advised to avoid overfilling tanks during heavy rain.") is None
    assert N.advice_of("Residents are no longer advised to avoid fishing in Swift Creek.") is None
    assert N.kind_of("Swift Creek update", "Residents are no longer advised to avoid fishing in Swift Creek.") == "lift"
    assert N.advice_of("The public is advised to avoid fishing and recreational activity in Swift Creek.") == \
        "The public is advised to avoid fishing and recreational activity in Swift Creek."


def test_advice_published_after_the_first_report_is_red_from_its_own_day():
    from build import status as S
    rep = rel("2025-02-16", "spill", "DEQ responds to animal waste spill in Duplin County",
              "DWR is investigating a spill of animal waste from Example Farm (Permit AWS123456) in Duplin County.")
    adv = rel("2025-02-18", "advice", "Advisory for Example Creek in Duplin County",
              "The public is advised to avoid fishing and recreational activity in Example Creek after the animal "
              "waste spill at Example Farm (Permit AWS123456).")
    recs, _ = N.records(state_of(rep, adv), AT)
    assert len(recs) == 1 and recs[0]["raw"]["_advisory_from"] == "2025-02-18"
    for st, end in (("advisory_active", None), ("advisory_lifted", "2025-02-25")):
        r = dict(recs[0], status=st, ended_at=end, raw=dict(recs[0]["raw"], ended_at_precision="day"))
        ivs = S.event_intervals(r, "NC", datetime(2025, 2, 20, tzinfo=timezone.utc))
        red = [iv for iv in ivs if iv["color"] == "red"]
        assert red and red[0]["start"] == datetime(2025, 2, 18, 5, tzinfo=timezone.utc), st
        assert all(iv["end"] is not None and iv["end"] <= datetime(2025, 2, 18, 5, tzinfo=timezone.utc)
                   for iv in ivs if iv["color"] != "red" and iv["start"] < red[0]["start"])


@pytest.mark.parametrize("text, published, start, end", [
    ("The spill was reported on February 17, 2025.", "2025-02-18", None, None),
    ("The spill was stopped on February 17, 2025.", "2025-02-18", None, None),
    ("The spill began on Monday, February 17, 2020.", "2025-02-18", "2020-02-17", None),
    ("The spill occurred on Feb. 15.", "2025-02-18", "2025-02-15", None),
    ("The discharge was discovered on April 30.", "2024-05-14", "2024-04-30", None),
    ("The spill began early on Saturday, Feb. 15, and continued until early Sunday, Feb. 16.", "2025-02-18",
     "2025-02-15", "2025-02-16"),
])
def test_a_start_only_from_a_clause_that_says_when_the_release_happened(text, published, start, end):
    d = N.dates_of(text, published)
    assert d.get("started") == start and d.get("ended") == end


def test_amounts_are_told_apart_by_their_clause():
    q = N.quantities_of("The lagoon holds 2,000,000 gallons. A spill of 1,000 gallons reached Example Creek. "
                        "The farm recovered 400 gallons.")
    assert q["capacity"] == ["2,000,000 gallons"] and q["released"] == ["1,000 gallons"]
    assert q["recovered"] == ["400 gallons"]
    r = rel("2025-02-18", "spill", "DEQ responds to animal waste spill in Duplin County",
            "The lagoon at Example Farm (Permit AWS123456) holds 2,000,000 gallons. A spill of 1,000 gallons of "
            "animal waste reached Example Creek. The farm recovered 400 gallons.")
    rec = N.records(state_of(r), AT)[0][0]
    assert rec["volume_gal"] == 1000 and rec["farm"]["quantity_as_written"] == "1,000 gallons"
    assert rec["raw"]["capacity_as_written"] == "2,000,000 gallons" and rec["farm"]["recovered_as_written"] == "400 gallons"


def test_an_amount_said_only_to_have_reached_water_is_no_release_volume(all_records):
    bladen = all_records[0][PR + "2023/01/28/state-investigating-release-hog-waste-lagoon-bladen-county"]
    assert bladen["volume_gal"] is None and "quantity_as_written" not in bladen["farm"]
    assert bladen["raw"]["quantity_reached_as_written"] == "nearly 30,000 gallons"


def test_an_emptied_state_rebuilds_beside_the_saved_events_until_every_one_is_read_again(tmp_path):
    state_path, out = tmp_path / "state.json", tmp_path / "events.json"
    recs, _ = N.records(read_all(extra=()), AT)
    out.write_text(json.dumps({"source_id": N.SOURCE_ID, "ok": True, "records": recs, "meta": {}}))
    args = ["--state", str(state_path), "--out", str(out), "--known", str(tmp_path / "none.json")]
    for n in N.LIST_PAGES:
        args += ["--list-file", f"{n}={FIX / f'list-{n}.html'}"]
    for u in N.known_urls():
        p = tmp_path / (u.rsplit("/", 1)[1] + ".html")
        p.write_text(page_of(u))
        args += ["--release-file", f"{u}={p}"]
    N.main(["--at", "2026-12-22T00:00:00Z"] + args)
    first = json.loads(out.read_text())
    assert first["meta"]["saved_events_behind"] == 5 and first["ok"] is False
    assert [r["event_id"] for r in first["records"]] == [r["event_id"] for r in recs]
    N.main(["--at", "2026-12-22T01:00:00Z"] + args)
    second = json.loads(out.read_text())
    assert second["ok"] is True and second["meta"]["saved_events_behind"] == 0
    assert sorted(r["event_id"] for r in second["records"]) == sorted(r["event_id"] for r in recs)


def test_a_candidate_beyond_the_budget_stays_scheduled_after_it_leaves_the_list():
    rows = [{"url": f"{PR}2026/12/{20 - i:02d}/animal-waste-spill-{i}", "title": "Animal waste spill", "teaser": "",
             "date": f"2026-12-{20 - i:02d}"} for i in range(7)]
    state = {}
    first = N.to_read(state, rows, [], AT, 5)
    assert len(first) == 5
    for u in first:
        state["releases"][u].update(read_at=AT)
    assert N.to_read(state, [], [], "2026-12-21T21:00:00Z", 5) == [r["url"] for r in rows[5:]][::-1]


def test_a_failed_page_waits_for_its_retry_and_stays_scheduled():
    state = {"releases": {NEUSE: {"url": NEUSE, "failures": 1, "failed_at": "2026-12-21T20:00:00Z"}}}
    assert N.to_read(state, [], [], "2026-12-21T20:30:00Z", 5) == []
    assert N.to_read(state, [], [], "2026-12-21T21:00:00Z", 5) == [NEUSE]


@pytest.mark.parametrize("change", ["loading", "one_row", "teaser"])
def test_a_placeholder_page_or_a_short_or_relaid_list_is_a_failed_read(change):
    if change == "loading":
        page = re.sub(r'(field--name-body[^>]*>).*?(</div>\s*<div\s*>\s*<h2 class="section-title">Related)',
                      r"\1<p>Loading</p>\2", page_of(DUPLIN), flags=re.S)
        with pytest.raises(ValueError):
            N.parse_release(page, DUPLIN)
        state = {}
        st = N.run(state, lists(), lambda u: page, AT, [DUPLIN])
        assert st["pages_failed"] == 1 and not state["releases"][DUPLIN].get("read_at")
        return
    page = lists()[0]
    if change == "one_row":
        parts = page.split('<div class="views-row">')
        page = parts[0] + '<div class="views-row">' + parts[1].split("</div>\n  </div>")[0] + "</div>\n  </div>"
    else:
        page = page.replace('views-field-body"', 'views-field-summary"')
    with pytest.raises(ValueError):
        N.parse_list(page)


def test_every_request_is_paid_from_the_budget_redirects_included(monkeypatch):
    calls, sleeps = [], []

    class Resp:
        def __init__(self, url, redirect):
            self.is_redirect, self.text, self.headers = redirect, page_of(DUPLIN) if not redirect else "", \
                {"location": url + "?moved=1"}

        def raise_for_status(self):
            return None

    def fake(url, **kw):
        calls.append(url)
        assert kw.get("allow_redirects") is False
        return Resp(url, "moved" not in url)
    monkeypatch.setattr(N, "http_get", fake)
    monkeypatch.setattr(N.time, "sleep", lambda s: sleeps.append(s))
    counter = N.Requests(N.REQUEST_BUDGET)
    got = 0
    for k in range(7):
        try:
            N.get_page(DUPLIN, counter, first=(k == 0))
            got += 1
        except ValueError:
            break
    assert counter.made == N.REQUEST_BUDGET == len(calls) and got == 3
    assert len(sleeps) == len(calls)            # a pause before each request sent, and before the refused one


# ---------------------------------------------------------------- advice, assertions, amounts, dates and joins in their own words

@pytest.mark.parametrize("sentence, opens", [
    ("Residents should stay out of Example Creek.", True),
    ("The public is advised to avoid fishing and recreational activity in Swift Creek.", True),
    ("Residents are advised not to swim in Example Creek.", True),
    ("Residents are not advised to avoid swimming in Example Creek.", False),
    ("Residents had been advised to avoid swimming in Example Creek.", False),
    ("Residents would be advised to avoid swimming in Example Creek if the spill reaches it.", False),
    ("Farmers are advised to avoid overfilling tanks near Example Creek.", False),
    ("Residents are no longer advised to avoid swimming in Example Creek.", False),
])
def test_advice_opens_only_on_affirmative_current_public_advice_about_a_named_water(sentence, opens):
    assert (N.advice_of(sentence) is not None) is opens


def test_a_lift_anywhere_in_the_body_lifts_and_never_opens():
    text = ("DWR has completed its sampling of Example Creek after the animal waste spill at Example Farm.\n"
            "Residents are no longer advised to avoid swimming in Example Creek.")
    assert N.kind_of("Update on Example Creek", text) == "lift"
    assert N.kind_of("Update", "Sampling continues.\nThe advisory for Example Creek has been lifted.") == "lift"
    assert N.kind_of("Advisory", "Residents should stay out of Example Creek until the advisory is lifted.") == "report"
    a = rel("2025-02-18", "advice", "Animal waste spill in Duplin County",
            "An animal waste spill from Example Farm (Permit AWS123456) reached Example Creek. Residents should stay "
            "out of Example Creek.")
    b = rel("2025-03-01", "update", "Update on Example Creek in Duplin County", text.replace(
        "Example Farm", "Example Farm (Permit AWS123456)"))
    r = N.records(state_of(a, b), AT)[0][0]
    assert r["status"] == "advisory_lifted" and r["raw"]["lifted_by"]["date"] == "2025-03-01"
    assert r["advice_text"] == "Residents should stay out of Example Creek."


@pytest.mark.parametrize("text, kept", [
    ("Animal waste from Example Farm spilled near the town of Dover.", True),
    ("The animal waste spill at Example Farm could have been prevented.", True),
    ("An animal waste spill did not occur at Example Farm.", False),
    ("A city sewage lagoon discharged wastewater into Example Creek.", False),
])
def test_the_municipal_hypothetical_and_denial_tests_apply_to_the_release_itself(text, kept):
    assert N.is_farm_release("DEQ update", text * 3)[0] is kept


@pytest.mark.parametrize("text, released, reached, volume", [
    ("Of 1,000 gallons of animal waste released from Example Farm, 400 gallons reached Example Creek.",
     ["1,000 gallons"], ["400 gallons"], 1000),
    ("Example Farm released between 1,000 and 2,000 gallons of animal waste.", ["between 1,000 and 2,000 gallons"],
     [], None),
    ("A spill of an estimated 84,000 gallons of waste reached an unnamed tributary of Doctors Creek.",
     ["an estimated 84,000 gallons"], [], 84000),
])
def test_each_amount_belongs_to_its_own_clause_and_a_range_is_kept_whole(text, released, reached, volume):
    q = N.quantities_of(text)
    assert q["released"] == released and q["reached"] == reached
    r = rel("2025-02-18", "spill", "Animal waste spill at Example Farm", text + " Example Farm (Permit AWS123456).")
    rec = N.records(state_of(r), AT)[0][0]
    assert rec["volume_gal"] == volume and rec["farm"]["quantity_as_written"] == released[0]


@pytest.mark.parametrize("text, start", [
    ("Inspectors investigated the spill on February 17, 2025.", None),
    ("The spill began early Saturday, Feb. 15, and continued until early Sunday, Feb. 16.", "2025-02-15"),
    ("The spill began early on Saturday, Feb. 15.", "2025-02-15"),
])
def test_a_start_only_where_the_date_describes_the_release(text, start):
    assert N.dates_of(text, "2025-02-18").get("started") == start


def test_an_undated_event_joins_a_later_notice_whose_spill_date_is_before_its_first_publication():
    a = rel("2025-02-18", "spill", "Animal waste spill in Duplin County",
            "DWR is investigating an animal waste spill from Example Farm (Permit AWS123456) in Duplin County.")
    b = rel("2025-02-20", "nov", "Notice of violation to Example Farm",
            "The animal waste spill from Example Farm (Permit AWS123456) began on January 1, 2024.")
    far = rel("2026-03-20", "penalty", "Penalty for Example Farm",
              "The animal waste spill from Example Farm (Permit AWS123456) began on January 1, 2024.")
    assert [len(r["raw"]["notices"]) for r in N.records(state_of(a, b), AT)[0]] == [2]
    assert [len(r["raw"]["notices"]) for r in N.records(state_of(a, far), AT)[0]] == [2]
    later = rel("2025-02-20", "nov2", "Notice of violation to Example Farm",
                "The animal waste spill from Example Farm (Permit AWS123456) began on February 19, 2025.")
    assert sorted(len(r["raw"]["notices"]) for r in N.records(state_of(a, later), AT)[0]) == [1, 1]


@pytest.mark.parametrize("text, published, start, told", [
    ("The June 12 press release describes the incident.", "2020-07-16", None, None),
    ("We issued a June 12 report about the lagoon breach.", "2020-07-16", None, None),
    ("There was no June 12 lagoon breach.", "2020-07-16", None, None),
    ("DEQ plans a June 12 lagoon release test.", "2020-07-16", None, None),
    ("DWR was notified of the June 12 lagoon breach.", "2020-07-16", "2020-06-12", None),   # dates the breach only
    ("Farm staff were notified on December 21, 2020.", "2020-12-23", None, None),          # not the agency
    ("DWR was notified on December 20-21, 2020.", "2020-12-23", None, None),               # a range
    ("DWR was notified on December 21.", "2020-12-23", None, None),                        # no year
    ("The Division of Water Resources was notified on December 21, 2020.", "2020-12-23", None, "2020-12-21"),
    ("DWR was notified on December 21, 2020 and immediately conducted an on-site inspection.", "2020-12-23", None,
     "2020-12-21"),
])
def test_a_date_is_the_start_only_for_the_release_itself_and_reported_only_for_the_agency_told_on_one_day(
        text, published, start, told):
    d = N.dates_of(text, published)
    assert (d.get("started"), d.get("notified")) == (start, told)


@pytest.mark.parametrize("text, published, start, told", [
    ("The June 12 lagoon breach did not occur.", "2020-07-16", None, None),            # denied after the noun
    ("The June 12 lagoon breach will be inspected by staff.", "2020-07-16", None, None),
    ("DWR was notified on December 21, 2020 through December 22, 2020.", "2020-12-23", None, None),
    ("DWR was notified on December 21, 2020 or December 22, 2020.", "2020-12-23", None, None),
    ("related to a June 12 animal waste lagoon breach. DWR staff inspected the farm.", "2020-07-16", "2020-06-12",
     None),
])
def test_the_whole_sentence_decides_a_start_and_a_range_of_any_form_gives_no_report_day(text, published, start, told):
    d = N.dates_of(text, published)
    assert (d.get("started"), d.get("notified")) == (start, told)
