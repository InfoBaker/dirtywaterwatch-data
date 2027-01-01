"""Holyoke's Ceased notices (2027-01-01).

A. A Ceased notice whose time line gives its time for the Ceased state ("[Ceased] ACTIVATED at", the city's CSO 009)
   states the time the discharge ceased: ingest/mail/ma_common.apply_ceased_time makes it the end, on the refresh side
   (operator_mail.build_list, kept_record) and in the one-step read.
B. A second Ceased notice stating a later end, with no Active notice between, joins the earlier one
   (operator_mail.link_chains, LATER_CEASED_BASIS), within ACTIVE_AGAIN_HOURS.
C. What stays: the platform hold, the guard for notices after the end in MassDEP's record, one chain per location.

The sequences are the public notices' own times, states, receipts and locations (the city's e-mail notices of Nov. 27
to Dec. 29, 2026); nothing else of a message is used."""
from __future__ import annotations

import copy
import json
from datetime import UTC, datetime, timedelta

from ingest import operator_mail as O
from ingest.mail import holyoke
from ingest.mail.ma_common import CEASED_STATE_BASIS, apply_ceased_time
from tests.test_holyoke_average_chains import (NOW, SPEC, TZ, _resolved, entries, notice, portal_hol020, shown,
                                              utc)

NOTE = "the time line reads 'ACTIVATED at' on a Ceased notice: read as the start; no end given"
BRACKET = {"active": "Active CSO", "update": "Active for 8 hours", "ceased": "Ceased"}


def line(local: str, bracket: str | None) -> str:
    """CSO 009's time line as the inbox keeps it (raw._time_line): 'ed].[Ceased] ACTIVATED at 12/24/26 21:20:00 EST'."""
    mo, rest = local.split("-")
    d, hm = rest.split()
    stamp = f"{mo}/{d}/26 {hm}:00 EST"
    return f"ed].[{bracket}] ACTIVATED at {stamp}" if bracket is not None else f"ACTIVATED at {stamp}"


def c009(state: str, local: str, received: str | None = None, *, bracket: str | None = "", trust="platform") -> dict:
    """A CSO 009 ("Partly Treated") record as the parser makes it: every state's time read as a start; a Ceased
    notice carries the note and no end."""
    r = notice("CSO 009", state, local, 5246440, received=utc(received) if received else None, partly=True,
               trust=trust)
    r["raw"]["_time_line"] = line(local, BRACKET[state] if bracket == "" else bracket)
    if state == "ceased":
        r["started_at"], r["ended_at"] = utc(local), None
    r["raw"]["_time_note"] = NOTE
    return r


# ---------------------------------------------------------------- A. the Ceased time

def test_a_ceased_notice_with_the_ceased_bracket_takes_its_time_as_the_end():
    r = c009("ceased", "12-24 21:20", "12-24 21:34")
    assert apply_ceased_time(r) == "ceased_time"
    assert (r["started_at"], r["ended_at"], r["status"]) == (None, utc("12-24 21:20"), "ended")
    assert r["raw"]["_ended_at_basis"] == CEASED_STATE_BASIS == 'the notice gives this time for its "Ceased" state'
    assert "_time_note" not in r["raw"]


def test_the_ceased_time_is_idempotent_and_case_and_spacing_free():
    r = c009("ceased", "12-24 21:20")
    apply_ceased_time(r)
    once = copy.deepcopy(r)
    assert apply_ceased_time(r) == "ceased_time" and r == once
    for text in ("[ceased] activated at 12/24/26 21:20:00 EST", "x.[ CEASED ]ACTIVATED  AT 12/24/26 21:20:00 EST"):
        s = c009("ceased", "12-24 21:20")
        s["raw"]["_time_line"] = text
        assert apply_ceased_time(s) == "ceased_time" and s["ended_at"] == utc("12-24 21:20")


def test_an_active_or_update_notice_with_its_own_bracket_is_untouched():
    for st in ("active", "update"):
        r = c009(st, "12-24 19:05", "12-25 00:04")
        before = copy.deepcopy(r)
        assert apply_ceased_time(r) is None and r == before
    # even a mismatched bracket on an Active notice: only a Ceased notice is changed
    r = c009("active", "12-24 19:05", bracket="Ceased")
    before = copy.deepcopy(r)
    assert apply_ceased_time(r) is None and r == before


def test_a_ceased_notice_with_another_bracket_or_none_is_untouched_and_counted():
    other = c009("ceased", "12-24 21:20", bracket="Active CSO")
    none_ = c009("ceased", "12-25 03:10", bracket=None)
    after = c009("ceased", "12-25 10:10")
    after["raw"]["_time_line"] = "[Ceased] ed].[Active CSO] ACTIVATED at 12/25/26 10:10:00 EST"   # Ceased, not last
    for r in (other, none_, after):
        before = copy.deepcopy(r)
        assert apply_ceased_time(r) == "activated_other" and r == before
    plain = notice("CSO 020", "ceased", "12-28 11:00", 190186)     # the other outlets' plain time line
    plain["raw"]["_time_line"] = "12/28/26 11:00:00 EST"
    assert apply_ceased_time(plain) is None and plain["ended_at"] == utc("12-28 11:00")
    out, meta = O.build_list("holyoke", SPEC, entries([other, none_, c009("ceased", "12-26 10:00"), plain]), {}, NOW,
                             None)
    assert meta["ceased_activated_other"] == 2 and meta["ceased_times_from_state_line"] == 1
    kept = {r["raw"]["_inbound_id"]: r for r in out}
    assert kept[other["raw"]["_inbound_id"]]["started_at"] == utc("12-24 21:20")      # as the parser left it
    assert kept[other["raw"]["_inbound_id"]]["raw"]["_time_note"] == NOTE


CSO_009_BODY = """Permittee : City of Holyoke Wastewater Pollution Control Permit #MA0101630
Location: CSO 009 Partly Treated
Time of discharge: ed].[Ceased] ACTIVATED at 12/24/26 21:20:00 EST
Estimated Volume (gallons): 5,246,440
The estimated volume is calculated by taking the total overflow volume for the last 3 years and dividing by the total number of overflow event for the last 3 years.
This Discharge is Ceased at this time.
Affected Water Bodies: Connecticut River
Avoid contact with these waterbodies for 48 hours after the discharge ceases due to increased health risks from bacteria and other pollutants. The discharge consists of rainwater and untreated sewage and waste.
Affected communities: Springfield, West Springfield, Agawam
"""


def test_the_one_step_read_equals_the_private_read_plus_the_refresh():
    from ingest.mail.ma_common import apply_average_volume, apply_place
    from ingest.mail.message import Mail
    spec = SPEC

    def mail():         # the parsed message itself: no sender, no address (the sender check is not under test)
        return Mail(inbound_id="c9", received_at="2026-12-25T02:34:00Z", list_id="holyoke", subject="CSO",
                    text=CSO_009_BODY)
    one = holyoke.parse(mail(), spec, {}).records[0]
    two = holyoke.parse(mail(), spec, None).records[0]
    assert two["started_at"] == utc("12-24 21:20") and two["ended_at"] is None     # the private read, unchanged
    assert two["raw"]["_time_note"] == NOTE
    apply_place(two, spec, {})
    apply_average_volume(two)
    assert apply_ceased_time(two) == "ceased_time"
    assert one == two
    assert (one["started_at"], one["ended_at"]) == (None, utc("12-24 21:20")) and one["raw"]["partly_treated"]
    # and through build_list (placed with the same lookups): the same record, links aside
    out, meta = O.build_list("holyoke", spec, [{"_id": "c9", "received_at": "2026-12-25T02:34:00Z",
                                                 "result": "notice", "trust": "platform", "note": None,
                                                 "records": [holyoke.parse(mail(), spec, None).records[0]]}],
                             {}, NOW, {})
    (r,) = out
    assert meta["ceased_times_from_state_line"] == 1
    assert {k: v for k, v in r.items() if k not in ("raw",)} == {k: v for k, v in one.items() if k not in ("raw",)}
    assert {k: v for k, v in r["raw"].items() if k != "_chain"} == one["raw"]


def test_a_record_kept_after_a_failed_read_is_converted(tmp_path, monkeypatch):
    import inbox
    monkeypatch.setattr(O, "ma_context", lambda lists: {})
    path = tmp_path / "ma-holyoke-everbridge.json"
    old = c009("ceased", "12-24 21:20", "12-24 21:34")
    old["raw"]["_chain"] = old["event_id"]
    path.write_text(json.dumps({"source_id": "ma-holyoke-everbridge", "ok": True, "last_ok_at": "2026-12-30T10:00:00Z",
                                "meta": {}, "count": 1, "records": [old]}))
    assert O.run({"holyoke": SPEC}, tmp_path, now=NOW, reader=lambda key: (None, inbox.ABSENT)) == 1
    doc = json.loads(path.read_text())
    (r,) = doc["records"]
    assert doc["ok"] is False and (r["started_at"], r["ended_at"]) == (None, utc("12-24 21:20"))
    assert r["raw"]["_ended_at_basis"] == CEASED_STATE_BASIS and "_time_note" not in r["raw"]
    assert O.kept_record(copy.deepcopy(r)) == r                       # idempotent


# CSO 009 ("Partly Treated"), Dec. 24 and 25, 2026: (state, Holyoke time of the notice, receipt)
CSO_009_DEC_24 = [("active", "12-24 09:15", "12-24 12:03"), ("update", "12-24 19:05", "12-25 00:04"),
                  ("active", "12-24 19:05", "12-25 00:05"), ("active", "12-24 20:05", "12-25 00:04"),
                  ("update", "12-24 20:05", "12-25 00:05"), ("ceased", "12-24 21:20", "12-24 21:34"),
                  ("active", "12-24 22:15", "12-25 00:04"), ("update", "12-24 22:15", "12-25 00:05"),
                  ("active", "12-25 01:20", "12-25 06:03"), ("update", "12-25 01:20", "12-25 06:03"),
                  ("ceased", "12-25 03:10", "12-25 03:19"), ("update", "12-25 04:10", "12-25 06:03"),
                  ("active", "12-25 04:10", "12-25 06:03"), ("active", "12-25 05:35", "12-25 06:03"),
                  ("ceased", "12-25 10:10", "12-25 12:03")]


def test_cso_009_dec_24_and_25_is_three_runs_each_closed_by_its_ceased_notice():
    recs = [c009(st, t, rec) for st, t, rec in CSO_009_DEC_24]
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    assert meta["ceased_times_from_state_line"] == 3 and meta["ceased_activated_other"] == 0
    # the three platform-proven Ceased notices each closed a run and are held (they end no record)
    assert meta["held_platform_only"] == 3 and len(out) == 12
    tops = sorted(_resolved(out), key=lambda r: r["started_at"])
    assert [(t["started_at"], t["raw"]["_notice_time"] if "_notice_time" in t["raw"] else t["started_at"],
             t["status"]) for t in tops] == [
        (utc("12-24 09:15"), utc("12-24 20:05"), "ongoing"),
        (utc("12-24 22:15"), utc("12-25 01:20"), "ongoing"),
        (utc("12-25 04:10"), utc("12-25 05:35"), "ongoing")]
    # the runs, from the linking itself (the held Ceased notices included)
    full = copy.deepcopy(recs)
    for r in full:
        apply_ceased_time(r)
    O.link_chains(full)
    chains = {}
    for r in full:
        chains.setdefault(r["raw"]["_chain"], []).append(r)
    assert len(chains) == 3
    for rs, end in zip(sorted(chains.values(), key=lambda rs: rs[0]["started_at"]),
                       ("12-24 21:20", "12-25 03:10", "12-25 10:10")):
        (c,) = [r for r in rs if r["raw"]["_notice_state"] == "ceased"]
        assert c["ended_at"] == utc(end) and c["parent_event_id"] and c["started_at"] == rs[0]["started_at"]
    # on main's reading each Ceased notice stood as a record of its own (a start, no end): none does now
    assert not [r for r in out if r["raw"]["_notice_state"] == "ceased"]


def test_cso_009_with_an_operator_proven_ceased_notice_ends_its_run():
    recs = [c009(st, t, rec, trust="operator" if st == "ceased" else "platform") for st, t, rec in CSO_009_DEC_24]
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    tops = _resolved(out)
    assert meta["held_platform_only"] == 0 and len(tops) == 3
    assert all(t["raw"]["_notice_state"] == "ceased" and t["status"] == "ended" for t in tops)


# ---------------------------------------------------------------- B. a later Ceased notice

def run(second_minutes: float, *, trust="platform", second_trust=None, between=None, first_received="12-07 10:30",
        second_received="12-08 05:08", portal=None):
    """CSO 020: Active 5:15, Ceased 9:10 (received 10:30), then a second Ceased notice the given minutes later (the
    shape of CSO 007 on Dec. 7: 9:10 and 9:25, the second received the next morning)."""
    a = notice("CSO 020", "active", "12-07 05:15", 190186)
    c1 = notice("CSO 020", "ceased", "12-07 09:10", 190186, received=utc(first_received), trust=trust)
    t2 = datetime(2026, 12, 7, 9, 10, tzinfo=TZ) + timedelta(minutes=second_minutes)
    c2 = notice("CSO 020", "ceased", "12-07 09:10", 190186, received=utc(second_received), trust=second_trust or trust)
    c2["ended_at"] = t2.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    recs = [a, c1] + ([between] if between else []) + [c2]
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {"ma-massdep": portal or []}, NOW, None)
    return a, c1, c2, out, meta


def test_a_second_ceased_notice_15_60_and_175_minutes_later_joins_the_first_and_is_the_newest():
    for m in (15, 60, 175):
        a, c1, c2, _, _ = run(m)
        recs = [copy.deepcopy(x) for x in (a, c1, c2)]
        O.link_chains(recs)
        aa, cc1, cc2 = recs
        assert cc1["parent_event_id"] == aa["event_id"] and cc2["parent_event_id"] == cc1["event_id"], m
        assert cc2["raw"]["_chain"] == aa["event_id"] and cc2["started_at"] == aa["started_at"]
        assert cc2["raw"]["_link_basis"] == O.LATER_CEASED_BASIS == (
            "a later Ceased notice for this outlet, grouped with the earlier one: we received no Active notice "
            "between them")


def test_platform_proven_both_are_held_and_the_runs_active_record_stays_shown_and_ongoing():
    a, c1, c2, out, meta = run(175)
    assert meta["held_platform_only"] == 2 and [r["event_id"] for r in out] == [a["event_id"]]
    assert _resolved(out)[0]["status"] == "ongoing"


def test_operator_proven_the_run_ends_at_the_later_time():
    a, c1, c2, out, meta = run(60, trust="operator")
    tops = _resolved(out)
    assert meta["held_platform_only"] == 0 and [t["event_id"] for t in tops] == [c2["event_id"]]
    assert tops[0]["ended_at"] == c2["ended_at"] and tops[0]["started_at"] == a["started_at"]
    # a platform-proven second notice after an operator-proven first one: not held on its own account, it replaces
    # the first and the later end is shown (more time after the discharge, never less)
    a, c1, c2, out, meta = run(60, trust="operator", second_trust="platform")
    assert meta["held_platform_only"] == 0 and [t["event_id"] for t in _resolved(out)] == [c2["event_id"]]
    # an operator-proven second notice after a held platform one ends the run at its time
    a, c1, c2, out, meta = run(60, trust="platform", second_trust="operator")
    tops = _resolved(out)
    assert meta["held_platform_only"] == 1 and [t["event_id"] for t in tops] == [c2["event_id"]]
    assert c2["ended_at"] == tops[0]["ended_at"] and tops[0]["parent_event_id"] == a["event_id"]


def test_exactly_12_hours_joins_and_one_second_more_stands_alone():
    a, c1, c2, out, _ = run(12 * 60, trust="operator")
    assert [t["event_id"] for t in _resolved(out)] == [c2["event_id"]]
    a, c1, c2, out, _ = run(12 * 60 + 1 / 60, trust="operator")
    got = {r["event_id"]: r for r in out}
    assert got[c2["event_id"]]["parent_event_id"] is None and got[c2["event_id"]]["raw"]["_chain"] == c2["event_id"]
    assert sorted(t["event_id"] for t in _resolved(out)) == sorted([c1["event_id"], c2["event_id"]])


def test_an_active_or_update_notice_between_makes_the_second_stand_alone_or_close_the_new_run():
    # an update stating 9:20, between the two Ceased notices in the order of work: it starts a run after the first
    # Ceased notice, and the second Ceased notice closes that run, as before this change
    upd = notice("CSO 020", "update", "12-07 09:20", 190186)
    a, c1, c2, out, _ = run(60, trust="operator", between=upd)
    got = {r["event_id"]: r for r in out}
    assert got[upd["event_id"]]["parent_event_id"] is None                      # a new run after the Ceased notice
    assert got[c2["event_id"]]["parent_event_id"] == upd["event_id"]            # the second closes the new run
    assert got[c2["event_id"]]["raw"]["_link_basis"] == "a Ceased notice for the outfall's open notice"
    act = notice("CSO 020", "active", "12-07 09:15", 190186)
    a, c1, c2, out, _ = run(60, trust="operator", between=act)
    got = {r["event_id"]: r for r in out}
    assert got[c2["event_id"]]["parent_event_id"] == act["event_id"]
    # an Active notice between whose run a Ceased notice already closed: a second Ceased notice after that one joins
    # that one, never the first
    act2 = notice("CSO 020", "active", "12-07 09:15", 190186)
    c3 = notice("CSO 020", "ceased", "12-07 09:30", 190186, trust="operator")
    a = notice("CSO 020", "active", "12-07 05:15", 190186)
    c1 = notice("CSO 020", "ceased", "12-07 09:10", 190186, trust="operator")
    c4 = notice("CSO 020", "ceased", "12-07 10:30", 190186, trust="operator")
    recs = [a, c1, act2, c3, c4]
    O.link_chains(recs)
    assert c4["parent_event_id"] == c3["event_id"] and c4["raw"]["_chain"] == act2["event_id"]
    # a Ceased notice that stands alone with an Active notice before it and none after the earlier Ceased notice
    lone = notice("CSO 020", "ceased", "12-07 11:00", 190186, trust="operator")
    lone2 = notice("CSO 020", "ceased", "12-07 11:45", 190186, trust="operator")
    recs = [lone, lone2]
    O.link_chains(recs)
    assert lone2["parent_event_id"] == lone["event_id"]          # a lone Ceased notice takes a later one too


def test_a_second_ceased_notice_with_an_earlier_end_received_later_closes_the_run_by_the_order_of_work():
    """Ceased A states 9:10 (received 10:30); Ceased B states 8:40 but is received the next day. The order of work is
    by the stated end: B closes the run and A, 30 minutes later, joins it as the later Ceased notice, so the run's end
    is the later time, 9:10, whichever arrived first."""
    a, c1, c2, out, _ = run(-30, trust="operator")
    got = {r["event_id"]: r for r in out}
    assert got[c2["event_id"]]["parent_event_id"] == a["event_id"]
    assert got[c1["event_id"]]["parent_event_id"] == c2["event_id"]
    assert got[c1["event_id"]]["raw"]["_link_basis"] == O.LATER_CEASED_BASIS
    tops = _resolved(out)
    assert [t["event_id"] for t in tops] == [c1["event_id"]] and tops[0]["ended_at"] == utc("12-07 09:10")


def test_the_10_minute_re_send_rule_is_unchanged_either_way():
    for m in (10, -10, 5, 0):
        a, c1, c2, out, _ = run(m, trust="operator")
        got = {r["event_id"]: r for r in out}
        # the one stating the earlier end closes the run (the order of work); the other is its re-send
        closer, resend = (c1, c2) if m >= 0 else (c2, c1)
        assert got[resend["event_id"]]["raw"]["_link_basis"] == \
            "the same cessation as the earlier Ceased notice (a re-send)", m
        assert got[resend["event_id"]]["parent_event_id"] == closer["event_id"]
        assert got[closer["event_id"]]["parent_event_id"] == a["event_id"]
    # platform-proven: the re-send is held with the Ceased notice it re-sends, as before
    a, c1, c2, out, meta = run(10)
    assert meta["held_platform_only"] == 2


def test_with_mass_deps_record_both_ceased_notices_are_its_duplicates_unless_later_than_its_end():
    p = portal_hol020(started_at="2026-12-07T05:15:00-05:00", published_at="2026-12-08T09:00:00-05:00",
                      raw={"_ended_before": "2026-12-08T09:00:00-05:00"})
    a, c1, c2, out, meta = run(60, portal=[p])
    assert meta["linked_to_portal"] == 3 and all(r["duplicate_of"] == p["event_id"] for r in out)
    assert meta["held_platform_only"] == 0
    # MassDEP's record ends at 9:40: the first Ceased notice (9:10) joins it; the second (10:10) stands on its own
    p2 = portal_hol020(started_at="2026-12-07T05:15:00-05:00", ended_at="2026-12-07T09:40:00-05:00",
                       time_precision="minute", raw={})
    for trust in ("platform", "operator"):
        a, c1, c2, out, meta = run(60, trust=trust, portal=[p2])
        got = {r["event_id"]: r for r in out}
        assert got[a["event_id"]]["duplicate_of"] == got[c1["event_id"]]["duplicate_of"] == p2["event_id"]
        cc2 = got[c2["event_id"]]
        assert cc2["duplicate_of"] is None and cc2["parent_event_id"] is None and cc2["raw"]["_chain"] == c2["event_id"]
        assert cc2["raw"]["_link_basis"] == O.AFTER_PORTAL_END_BASIS
        # parent links never cross the split
        for r in out:
            par = got.get(r.get("parent_event_id"))
            if par is not None:
                assert bool(par.get("duplicate_of")) == bool(r.get("duplicate_of")), r["event_id"]
        assert [t["event_id"] for t in _resolved(out)] == [c2["event_id"]]
    # MassDEP's record ends at 9:00: both Ceased notices are later; the first stands, the second replaces it (later end)
    p3 = portal_hol020(started_at="2026-12-07T05:15:00-05:00", ended_at="2026-12-07T09:00:00-05:00",
                       time_precision="minute", raw={})
    a, c1, c2, out, meta = run(60, portal=[p3])
    got = {r["event_id"]: r for r in out}
    assert got[a["event_id"]]["duplicate_of"] == p3["event_id"]
    assert got[c1["event_id"]]["parent_event_id"] is None and got[c2["event_id"]]["parent_event_id"] == c1["event_id"]
    assert meta["held_platform_only"] == 0
    tops = _resolved(out)
    assert [t["event_id"] for t in tops] == [c2["event_id"]] and tops[0]["ended_at"] == c2["ended_at"]


def test_cso_009_dec_7_ceased_at_9_55_and_11_30_are_one_end():
    recs = [c009("active", "12-07 05:00", "12-07 06:03"), c009("active", "12-07 06:55", "12-07 12:03"),
            c009("ceased", "12-07 09:55", "12-07 10:03"), c009("ceased", "12-07 11:30", "12-07 12:03")]
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    assert meta["held_platform_only"] == 2 and meta["ceased_times_from_state_line"] == 2
    tops = shown(out)
    assert len(tops) == 1 and tops[0]["status"] == "ongoing" and tops[0]["raw"]["_notice_time"] == utc("12-07 06:55")


def test_linking_again_on_the_records_it_produced_gives_the_same_result():
    recs = [c009(st, t, rec) for st, t, rec in CSO_009_DEC_24] + \
        [c009("ceased", "12-25 11:00", "12-25 14:00")]                         # a later Ceased notice of run 3
    out, _ = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    full = copy.deepcopy(recs)
    for r in full:
        apply_ceased_time(r)
    O.link_chains(full)
    assert full[-1]["raw"]["_link_basis"] == O.LATER_CEASED_BASIS
    again, _ = O.build_list("holyoke", SPEC, entries(full), {}, NOW, None)
    assert again == out


# ---------------------------------------------------------------- Astra review 2027-01-01

def test_p2_5_the_ceased_bracket_must_govern_the_one_time_on_the_line():
    for text in ("ed].[Active CSO] ACTIVATED at 12/24/26 09:15:00 EST [Ceased] ACTIVATED at 12/24/26 21:20:00 EST",
                 "ed].[Ceased] ACTIVATED at 12/24/26 21:20:00 EST [Active CSO] ACTIVATED at 12/24/26 09:15:00 EST",
                 "ed].[Ceased] ACTIVATED at 12/24/26 09:15:00 EST 12/24/26 21:20:00 EST",
                 "12/24/26 09:15:00 EST ed].[Ceased] ACTIVATED at 12/24/26 21:20:00 EST"):
        r = c009("ceased", "12-24 09:15")
        r["raw"]["_time_line"] = text
        before = copy.deepcopy(r)
        assert apply_ceased_time(r) == "activated_other", text
        assert r == before
    out, meta = O.build_list("holyoke", SPEC, entries([r]), {}, NOW, None)
    assert meta["ceased_activated_other"] == 1 and meta["ceased_times_from_state_line"] == 0


def _red_end(out: list[dict], portal: list[dict] = ()) -> datetime | None:
    """The latest time red reaches at the location: build.status intervals of every record shown (MassDEP's
    included), evaluated on Dec. 7, 2026 at 10:00 Holyoke time."""
    from build import status as S
    every = list(out) + [{**p, "source_id": "ma-massdep", "event_type": "cso"} for p in portal]
    by_id = {r["event_id"]: r for r in every}
    sup, eff = S.resolve_revisions(every, by_id)
    now, rules, ends = datetime(2026, 12, 7, 15, 0, tzinfo=UTC), S.load_rules(), []
    for r in every:
        if r.get("duplicate_of") or r["event_id"] in sup:
            continue
        ev = {**eff.get(r["event_id"], r), "water_slugs": ["connecticut-river-ma"]}
        ends += [iv["end"] for iv in S.event_intervals(ev, "MA", now, rules=rules) if iv["color"] == "red"]
    assert all(e is not None for e in ends)
    return max(ends) if ends else None


def _astra(case: str):
    """Astra's sequences (times Holyoke's clock, Dec. 2026), all platform-proven unless said: "split2" and "split3"
    (P1-1, two and three Ceased notices, MassDEP 05:00 to 10:00), "update" (P1-2), "week" (P1-3)."""
    if case == "week":
        a = notice("CSO 020", "active", "12-01 05:00", 190186)
        u = notice("CSO 020", "update", "12-01 05:00", 190186, received=utc("12-07 05:00"))
        return [a, u, notice("CSO 020", "ceased", "12-07 06:00", 190186),
                notice("CSO 020", "ceased", "12-07 07:00", 190186)], []
    a = notice("CSO 020", "active", "12-07 05:00", 190186)
    u = notice("CSO 020", "update", "12-07 05:00", 190186, received=utc("12-07 13:00"))
    if case == "update":
        return [a, u, notice("CSO 020", "ceased", "12-07 09:00", 190186),
                notice("CSO 020", "ceased", "12-07 10:00", 190186, trust="operator")], []
    p = portal_hol020(started_at="2026-12-07T05:00:00-05:00", ended_at="2026-12-07T10:00:00-05:00",
                      time_precision="minute", raw={})
    n = int(case[-1])
    cs = [notice("CSO 020", "ceased", t, 190186) for t in ("12-07 09:00", "12-07 14:00", "12-07 15:00")[:n]]
    return [a, u] + cs, [p]


# main's reading (data main 99ab53e8, run on the same sequences): the latest red at the location, UTC
MAIN_RED_END = {"split2": "2026-12-14T10:00", "split3": "2026-12-14T10:00", "update": "2026-12-14T10:00",
                "week": "2026-12-09T12:00"}


def test_p1_1_a_later_ceased_notice_re_parented_to_an_update_after_the_split_is_held():
    """Active 05:00; update restating 05:00, received 13:00; Ceased 09:00; later Ceased 14:00 (and 15:00); MassDEP 05:00
    to 10:00: the update and the later Ceased notices are after MassDEP's end; the update stays shown and ongoing."""
    for n in (2, 3):
        recs, portal = _astra(f"split{n}")
        out, meta = O.build_list("holyoke", SPEC, entries(recs), {"ma-massdep": portal}, NOW, None)
        u = recs[1]
        tops = _resolved(out)
        assert [t["event_id"] for t in tops] == [u["event_id"]] and tops[0]["status"] == "ongoing", n
        assert meta["held_platform_only"] == n - 1                     # the later Ceased notices, held
        # the re-parented notice says what it now is: a Ceased notice closing the update's run
        full = copy.deepcopy(recs)
        O.link_chains(full)
        O.link_portal(full, portal, SPEC["npdes_permit"])
        c2 = full[3]
        assert c2["parent_event_id"] == u["event_id"] and c2["raw"]["_link_basis"] == O.CLOSING_BASIS
        assert full[2]["raw"]["_link_basis"].startswith(O.CLOSING_BASIS) and full[2]["duplicate_of"]
        if n == 3:
            assert full[4]["parent_event_id"] == c2["event_id"]
            assert full[4]["raw"]["_link_basis"] == O.LATER_CEASED_BASIS
        assert _red_end(out, portal).strftime("%Y-%m-%dT%H:%M") >= MAIN_RED_END[f"split{n}"]


def test_p1_2_a_later_ceased_notice_never_ends_activity_an_update_showed():
    """Active 05:00; update restating 05:00, received 13:00; platform Ceased 09:00; operator-proven Ceased 10:00; no
    MassDEP record: 10:00 is before the update's receipt, so the second Ceased notice stands alone and the run stays
    ongoing."""
    recs, _ = _astra("update")
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    got = {r["event_id"]: r for r in out}
    c2 = got[recs[3]["event_id"]]
    assert c2["parent_event_id"] is None and c2["raw"]["_chain"] == c2["event_id"] and "_link_basis" not in c2["raw"]
    tops = {t["event_id"]: t for t in _resolved(out)}
    assert recs[1]["event_id"] in tops and tops[recs[1]["event_id"]]["status"] == "ongoing"
    assert c2["event_id"] in tops and meta["held_platform_only"] == 1
    assert _red_end(out).strftime("%Y-%m-%dT%H:%M") >= MAIN_RED_END["update"]


def test_p1_3_a_later_ceased_notice_beyond_72_hours_of_the_runs_newest_own_time_stands_alone():
    """Active Dec. 1 05:00; update restating it, received Dec. 7 05:00; platform Ceased Dec. 7 06:00 and 07:00: the
    ongoing record's red counts from Dec. 1, so the second Ceased notice stands alone with its end."""
    recs, _ = _astra("week")
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    got = {r["event_id"]: r for r in out}
    c2 = got[recs[3]["event_id"]]
    assert c2["parent_event_id"] is None and c2["ended_at"] == utc("12-07 07:00") and meta["held_platform_only"] == 1
    assert c2["event_id"] in {t["event_id"] for t in _resolved(out)}
    assert _red_end(out).strftime("%Y-%m-%dT%H:%M") >= MAIN_RED_END["week"]
    # within 72 hours of the newest notice's own time it joins (and the ongoing record's red outlasts it)
    def seq(second):
        a = notice("CSO 020", "active", "12-05 07:00", 190186)
        u = notice("CSO 020", "update", "12-05 07:00", 190186, received=utc("12-07 05:00"))
        c1 = notice("CSO 020", "ceased", "12-07 20:00", 190186)
        c2 = notice("CSO 020", "ceased", second, 190186)
        O.link_chains([a, u, c1, c2])
        return c1, c2
    c1, c2 = seq("12-08 07:00")                                       # 72 h exactly after Dec. 5 07:00
    assert c2["parent_event_id"] == c1["event_id"] and c2["raw"]["_link_basis"] == O.LATER_CEASED_BASIS
    c1, c2 = seq("12-08 07:01")                                       # one minute more: alone
    assert c2["parent_event_id"] is None and c2["raw"]["_chain"] == c2["event_id"]


# ---------------------------------------------------------------- Astra pass 2: boundaries

def test_pass2_condition_3_at_equality_with_the_runs_latest_moment():
    """Active Dec. 7 05:00; update restating 05:00, received 13:00 (the run's latest moment); platform Ceased 09:00;
    an operator-proven Ceased notice one second before 13:00 stands alone, at 13:00 and one second after it joins."""
    for second, joins in (("2026-12-07T17:59:59Z", False), ("2026-12-07T18:00:00Z", True),
                          ("2026-12-07T18:00:01Z", True)):
        a = notice("CSO 020", "active", "12-07 05:00", 190186)
        u = notice("CSO 020", "update", "12-07 05:00", 190186, received=utc("12-07 13:00"))
        c1 = notice("CSO 020", "ceased", "12-07 09:00", 190186)
        c2 = notice("CSO 020", "ceased", "12-07 09:00", 190186, trust="operator")
        c2["ended_at"] = second
        O.link_chains([a, u, c1, c2])
        assert c1["parent_event_id"] == u["event_id"], second
        if joins:
            assert c2["parent_event_id"] == c1["event_id"], second
            assert c2["raw"]["_link_basis"] == O.LATER_CEASED_BASIS, second
        else:
            assert c2["parent_event_id"] is None and "_link_basis" not in c2["raw"], second
            assert c2["raw"]["_chain"] == c2["event_id"]


def test_pass2_the_run_guards_reset_when_a_ceased_notice_closes_no_run():
    """Active Dec. 1 05:00; update restating it, received Dec. 7 05:00; platform Ceased Dec. 7 06:00 (closes the run),
    07:00 (beyond 72 hours of the run's newest own time: alone) and 08:00 (joins the lone 07:00 one, which closed no
    run, and replaces it)."""
    def seq(with_last=True):
        a = notice("CSO 020", "active", "12-01 05:00", 190186)
        u = notice("CSO 020", "update", "12-01 05:00", 190186, received=utc("12-07 05:00"))
        cs = [notice("CSO 020", "ceased", t, 190186) for t in ("12-07 06:00", "12-07 07:00", "12-07 08:00")]
        return [a, u] + (cs if with_last else cs[:2])
    recs = seq()
    linked = copy.deepcopy(recs)
    O.link_chains(linked)
    a, u, c6, c7, c8 = linked
    assert c6["parent_event_id"] == u["event_id"]
    assert c7["parent_event_id"] is None and c7["raw"]["_chain"] == c7["event_id"]
    assert c8["parent_event_id"] == c7["event_id"] and c8["raw"]["_link_basis"] == O.LATER_CEASED_BASIS
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    tops = {t["event_id"]: t for t in _resolved(out)}
    assert c8["event_id"] in tops and c7["event_id"] not in tops and meta["held_platform_only"] == 1
    assert tops[c8["event_id"]]["ended_at"] == utc("12-07 08:00")
    without, _ = O.build_list("holyoke", SPEC, entries(seq(False)), {}, NOW, None)
    assert _red_end(out) >= _red_end(without)
