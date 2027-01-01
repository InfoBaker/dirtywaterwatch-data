"""South Carolina DES's overflow list moves its window: on 2027-01-01 the list went from 1,840 rows to 1,374, and the 466
reports that left were every report DES received in 2023. A drop explained by one year of receipts (or starts) falling
out of the list is a whole read: the reports that left keep their records, meta.window says where the list now starts,
and the next reads are checked against the new count. Any other drop is still a read cut short. Rows are invented,
shaped like the list's.
Run from pipeline/: python -m pytest tests/test_sc_des_overflows_window.py -q
"""
from __future__ import annotations

import json
from datetime import date

import pytest

import common
from ingest import sc_des_overflows as SC
from test_ingest_sc_des_overflows import PERMITS, ROWS, Service

TODAY = date(2027, 1, 1)


def row(i, received, start=None):
    """An invented report received at `received` (a date), starting the day before unless `start` is given."""
    start = start or f"{received[:8]}{int(received[8:10]) - 1 or 1:02d}"
    return dict(ROWS["newest"], submissionId=f"-7{i:018d}",
                eventStartDate=f"{start}T08:00:00.0000000-05:00", eventEndDate=f"{start}T09:00:00.0000000-05:00",
                submissionReceivedDate=f"{received}T10:00:00.0000000-05:00")


OLD = [row(i, f"2023-{1 + i % 12:02d}-15") for i in range(12)]            # received in 2023
KEPT = [row(100 + i, f"{2024 + i % 3}-{1 + i % 12:02d}-10") for i in range(8)]   # received 2024 to 2026


def held(rows, fetched="2026-12-31T23:39:00Z"):
    out, _ = SC.build(rows, fetched, [], PERMITS)
    return out


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path / "events")
    monkeypatch.setattr(SC, "EVENTS_DIR", tmp_path / "events")
    monkeypatch.setattr(SC, "EPA_EVENTS", tmp_path / "events" / "echo-sewer-overflow.json")
    monkeypatch.setattr(SC, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(SC, "ROOT", tmp_path)
    monkeypatch.setattr(SC, "permit_index", lambda rows=None: PERMITS)

    def save_raw(sid, content, ext):
        p = tmp_path / "raw" / "save.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return p
    monkeypatch.setattr(SC, "save_raw", save_raw)
    return tmp_path


def events(tmp_path):
    return json.loads((tmp_path / "events" / "sc-des-overflow-list.json").read_text())


def state(tmp_path):
    return json.loads((tmp_path / "state.json").read_text())


def first_read(env, monkeypatch, rows):
    monkeypatch.setattr(SC, "session", lambda: Service(rows))
    assert SC.main([]) == 0
    assert state(env)["last_complete_rows"] == len(rows)
    return events(env)


def test_a_year_of_receipts_leaving_the_list_is_a_whole_read_and_every_record_is_kept(env, monkeypatch):
    before = first_read(env, monkeypatch, OLD + KEPT)
    monkeypatch.setattr(SC, "session", lambda: Service(KEPT))
    assert SC.main([]) == 0
    after = events(env)
    assert after["ok"] is True and after["error"] is None
    assert {r["event_id"] for r in after["records"]} == {r["event_id"] for r in before["records"]}
    old_ids = {f"{SC.SOURCE_ID}:{SC.row_key(r)}" for r in OLD}
    by_id = {r["event_id"]: r for r in after["records"]}
    assert all(by_id[i]["raw"].get("_missing_from_list_since") for i in old_ids)
    assert not any(r["raw"].get("_missing_from_list_since") for i, r in by_id.items() if i not in old_ids)
    prior = {r["event_id"]: r for r in before["records"]}
    for i in old_ids:                              # a report that left is kept as it was, with the one mark
        a = {k: v for k, v in prior[i].items() if k != "raw"}
        b = {k: v for k, v in by_id[i].items() if k != "raw"}
        assert a == b
        assert {k: v for k, v in by_id[i]["raw"].items() if k != "_missing_from_list_since"} == prior[i]["raw"]
    w = after["meta"]["window"]
    assert w["field"] == "submissionReceivedDate" and w["first_year"] == 2024 and w["left"] == 12
    assert w["first_served"] == min(r["submissionReceivedDate"] for r in KEPT)
    assert state(env)["last_complete_rows"] == len(KEPT) and state(env)["window"]["first_year"] == 2024


def test_the_next_read_is_checked_against_the_new_count(env, monkeypatch):
    first_read(env, monkeypatch, OLD + KEPT)
    monkeypatch.setattr(SC, "session", lambda: Service(KEPT))
    assert SC.main([]) == 0
    assert SC.main([]) == 0                        # the same list again: nothing left, no new window
    assert events(env)["meta"]["window"]["left"] == 12
    more = [row(200 + i, f"2026-{1 + i % 12:02d}-20") for i in range(10)]
    monkeypatch.setattr(SC, "session", lambda: Service(KEPT + more))
    assert SC.main([]) == 0
    monkeypatch.setattr(SC, "session", lambda: Service(KEPT[:2] + more[:4]))
    assert SC.main([]) == 1 and "cut short" in events(env)["error"]


def test_a_drop_that_is_not_one_date_cut_is_still_cut_short(env, monkeypatch):
    before = first_read(env, monkeypatch, OLD + KEPT)
    monkeypatch.setattr(SC, "session", lambda: Service(KEPT[1:]))      # 2023 and one 2024 receipt left
    assert SC.main([]) == 1
    after = events(env)
    assert after["ok"] is False and "cut short" in after["error"] and after["records"] == before["records"]
    assert state(env)["last_complete_rows"] == len(OLD + KEPT) and "window" not in state(env)


def test_the_saved_count_of_the_old_list_is_put_right_at_the_first_read(env, monkeypatch):
    # the state as it stood on 2027-01-01: the last complete read counted the old list, then reads were refused
    first_read(env, monkeypatch, OLD + KEPT)
    monkeypatch.setattr(SC, "session", lambda: Service(KEPT))
    s = state(env)
    assert s["last_complete_rows"] == 20 and "window" not in s
    assert SC.main([]) == 0 and state(env)["last_complete_rows"] == 8


def test_a_report_removed_before_does_not_count_as_leaving_now():
    records = held(OLD + KEPT)
    removed = next(r for r in records if r["raw"]["submissionReceivedDate"].startswith("2025"))
    removed["raw"]["_missing_from_list_since"] = "2026-06-01T00:00:00Z"
    rows = [r for r in KEPT if SC.row_key(r) != SC.row_key(removed["raw"])]
    w = SC.check_read(rows, 19, records, TODAY)
    assert w["left"] == 12 and w["first_year"] == 2024


@pytest.mark.parametrize("rows_now, why", [
    ([row(300 + i, "2027-01-01") for i in range(3)], "the list would start this year"),
    (KEPT[:3], "receipts from 2024 to 2026 left as well"),
])
def test_a_cut_at_this_year_or_a_partial_year_is_cut_short(rows_now, why):
    records = held(OLD + KEPT + [r for r in rows_now if r not in KEPT])
    with pytest.raises(SC.BadRead, match="cut short"):
        SC.check_read(rows_now, len(records), records, TODAY)


def test_a_report_that_left_with_no_readable_time_is_no_clean_cut():
    records = held(OLD + KEPT)
    bad = next(r for r in records if r["raw"]["submissionReceivedDate"].startswith("2023"))
    bad["raw"]["submissionReceivedDate"] = bad["raw"]["eventStartDate"] = "not a time"
    with pytest.raises(SC.BadRead, match="cut short"):
        SC.check_read(KEPT, 20, records, TODAY)


def test_starts_decide_when_receipts_do_not():
    old = [row(400 + i, "2024-02-01", start="2023-06-01") for i in range(12)]    # received 2024, started 2023
    kept = [row(500 + i, "2024-01-05", start="2024-01-02") for i in range(8)]
    records = held(old + kept)
    w = SC.check_read(kept, 20, records, TODAY)
    assert w["field"] == "eventStartDate" and w["first_year"] == 2024


def test_without_the_held_records_the_guard_is_unchanged():
    with pytest.raises(SC.BadRead, match="cut short"):
        SC.check_read(KEPT, 20)
    with pytest.raises(SC.BadRead, match="cut short"):
        SC.check_read(KEPT, 20, [], TODAY)


def test_a_report_that_left_is_carried_forward_as_held_whatever_the_lookup(env, monkeypatch):
    before = first_read(env, monkeypatch, OLD + KEPT)
    doc = events(env)
    one = next(r for r in doc["records"] if r["raw"]["submissionId"] == OLD[0]["submissionId"])
    one["raw"]["agencyExtraDetail"] = "a field the list gave once"         # a saved field outside FIELDS
    one.update(discharger_id="sc-held-operator", discharger_name="Held Operator Name")
    (env / "events" / "sc-des-overflow-list.json").write_text(json.dumps(doc))
    held_copy = json.loads(json.dumps(one))
    monkeypatch.setattr(SC, "permit_index", lambda rows=None: {"SC0037541": ("sc-other", "Another Name")})
    monkeypatch.setattr(SC, "session", lambda: Service(KEPT))
    assert SC.main([]) == 0
    after = {r["event_id"]: r for r in events(env)["records"]}[one["event_id"]]
    mark = after["raw"].pop("_missing_from_list_since")
    assert mark and json.dumps(after, sort_keys=True) == json.dumps(held_copy, sort_keys=True)
    assert len(events(env)["records"]) == len(before["records"])


def test_an_ordinary_removal_is_carried_forward_the_same_way():
    records = held(OLD + KEPT)
    gone = records[0]
    gone["raw"]["agencyExtraDetail"] = "kept"
    rows = [r for r in OLD + KEPT if SC.row_key(r) != SC.row_key(gone["raw"])]
    out, stats = SC.build(rows, "2027-01-02T10:00:00Z", records, {})
    after = next(r for r in out if r["event_id"] == gone["event_id"])
    assert after["raw"].pop("_missing_from_list_since") == "2027-01-02T10:00:00Z"
    assert json.dumps(after, sort_keys=True) == json.dumps(gone, sort_keys=True)
    assert stats["kept_from_earlier_runs"] == 1


def test_rows_the_site_does_not_publish_count_in_the_cut(env, monkeypatch):
    withdrawn = [dict(r, reportStatusId="WITHDRAWN", reportStatusDescription="Withdrawn") for r in OLD]
    first_read(env, monkeypatch, withdrawn + KEPT)
    assert len(events(env)["records"]) == len(KEPT)                         # the twelve are left out
    assert len(state(env)["row_index"]) == 20
    monkeypatch.setattr(SC, "session", lambda: Service(KEPT))
    assert SC.main([]) == 0
    w = events(env)["meta"]["window"]
    assert w["left"] == 12 and w["first_year"] == 2024 and state(env)["last_complete_rows"] == 8
    assert len(state(env)["row_index"]) == 8


def test_without_an_index_the_held_records_decide_and_the_index_is_written(env, monkeypatch):
    first_read(env, monkeypatch, OLD + KEPT)
    s = state(env)
    s.pop("row_index")                                                      # the state as it stood on 2027-01-01
    (env / "state.json").write_text(json.dumps(s))
    monkeypatch.setattr(SC, "session", lambda: Service(KEPT))
    assert SC.main([]) == 0 and events(env)["meta"]["window"]["left"] == 12
    assert sorted(state(env)["row_index"]) == sorted(SC.row_key(r) for r in KEPT)
