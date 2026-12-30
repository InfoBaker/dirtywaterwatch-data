"""Holyoke's averages and repeated notices (2026-12-30).

1. The figure on a Holyoke notice is the outlet's three-year average per overflow, by the notice's own sentence: it is
   carried apart (raw.average_volume), never as the discharge's volume (ingest/mail/ma_common.apply_average_volume,
   applied by the refresh in ingest/operator_mail.build_list).
2. An outlet's repeated Active notices with no Ceased notice between them are one discharge (operator_mail.link_chains,
   ACTIVE_AGAIN_HOURS), per notice location.

The notice sequences below are the public notices' own times, states, locations and figures (the city's e-mail
notices of Dec. 5 and Dec. 28 to 30, 2026, and MassDEP's portal record HOL018 of Dec. 5); nothing else of a message is
used."""
from __future__ import annotations

import copy
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from ingest import operator_mail as O
from ingest.mail.ma_common import apply_average_volume

TZ = ZoneInfo("America/New_York")
PERMIT = "MA0101630"
METHOD = ("The estimated volume is calculated by taking the total overflow volume for the last 3 years and dividing "
          "by the total number of overflow event for the last 3 years.")
SPEC = {"kind": "notices", "parser": "holyoke", "source_id": "ma-holyoke-everbridge", "operator": "ma-holyoke",
        "npdes_permit": PERMIT, "outfall_prefix": "HOL", "town": "HOLYOKE",
        "platform": {"domains": ["everbridge.net"], "allow_platform_from": True,
                     "body_marks": [PERMIT, "453003085611624"], "header_marks": [], "stands_alone": True},
        "since": "2026-11-17T01:00:00Z"}
NUM = {"CSO 018": (18, ""), "CSO 018B": (18, "B"), "CSO 018_1": (18, ""), "CSO 020": (20, ""), "CSO 009": (9, ""),
       "CSO 021B": (21, "B")}


def utc(local: str) -> str:
    """'12-28 10:15' (Holyoke's clock, 2026) -> ISO UTC."""
    d = datetime.strptime(f"2026-{local}", "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


_n = [0]


def notice(loc: str, state: str, local: str, gal: int, *, received: str | None = None, partly=False,
           method: str | None = METHOD, trust="platform") -> dict:
    """A record as ma_record makes it from a Holyoke notice (unplaced, as the inbox holds it)."""
    _n[0] += 1
    t = utc(local)
    num, suf = NUM[loc]
    raw = {"_channel": "email", "_list": "holyoke", "_inbound_id": f"m{_n[0]}", "_received_at": received or t,
           "_notice_state": state, "_outfall_key": num, "_outfall_suffix": suf, "location": loc, "_trust": trust}
    if method:
        raw["volume_method"] = method
    if partly:
        raw["partly_treated"] = True
    return {"event_id": f"ma-holyoke-everbridge:m{_n[0]}:1", "source_id": "ma-holyoke-everbridge",
            "npdes_permit": PERMIT, "outfall_id": loc, "event_type": "cso",
            "status": "ongoing" if state in ("active", "update") else "ended",
            "started_at": t if state != "ceased" else None, "ended_at": t if state == "ceased" else None,
            "published_at": received or t, "volume_gal": gal, "volume_text": f"{gal:,}",
            "estimate_flag": "estimated", "duplicate_of": None, "parent_event_id": None, "raw": raw}


def entries(recs: list[dict]) -> list[dict]:
    return [{"_id": r["raw"]["_inbound_id"], "received_at": r["raw"]["_received_at"], "result": "notice",
             "trust": "platform", "note": None, "records": [r]} for r in recs]


NOW = datetime(2026, 12, 30, 18, 0, tzinfo=UTC)


# ---------------------------------------------------------------- 1. the average leaves the volume

def test_the_average_moves_out_of_the_volume_with_its_sentence_and_years():
    r = notice("CSO 020", "active", "12-28 10:15", 190186)
    assert apply_average_volume(r) == "average"
    assert (r["volume_gal"], r["volume_text"], r["estimate_flag"]) == (None, None, "unknown")
    assert r["raw"]["average_volume"] == {"gallons": 190186, "text": "190,186", "years": 3, "method": METHOD}
    assert r["raw"]["volume_method"] == METHOD                  # left as the notice gave it


def test_moving_the_average_is_idempotent():
    r = notice("CSO 009", "active", "12-28 10:15", 5246440, partly=True)
    apply_average_volume(r)
    once = copy.deepcopy(r)
    assert apply_average_volume(r) == "average" and r == once


def test_a_figure_without_the_sentence_stays_a_volume_and_is_counted():
    r = notice("CSO 020", "active", "12-28 10:15", 190186, method=None)
    assert apply_average_volume(r) == "volume"
    assert (r["volume_gal"], r["estimate_flag"]) == (190186, "estimated") and "average_volume" not in r["raw"]
    other = notice("CSO 020", "active", "12-28 11:15", 1000, method="The volume was measured by a flow meter.")
    assert apply_average_volume(other) == "volume" and other["volume_gal"] == 1000
    # another number of years is read as written
    five = notice("CSO 020", "active", "12-28 12:15", 7, method=METHOD.replace("3 years", "5 years"))
    apply_average_volume(five)
    assert five["raw"]["average_volume"]["years"] == 5


def test_build_list_moves_every_average_and_counts_both_kinds():
    recs = [notice("CSO 020", "active", "12-28 10:15", 190186), notice("CSO 020", "active", "12-28 10:55", 190186),
            notice("CSO 021B", "active", "12-28 10:20", 225192, method=None)]
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    assert meta["average_volumes"] == 2 and meta["volumes_without_average_method"] == 1
    assert sum(r["volume_gal"] or 0 for r in out) == 225192          # only the figure without the sentence
    again, meta2 = O.build_list("holyoke", SPEC, entries(out), {}, NOW, None)
    assert meta2["average_volumes"] == 2 and [r["raw"].get("average_volume") for r in again] == \
        [r["raw"].get("average_volume") for r in out]


# ---------------------------------------------------------------- 2. one discharge, one chain, per notice location

# CSO 020, Dec. 28 to 30, 2026: (state, Holyoke time of the notice, receipt); 60 Active notices and 7 updates, one
# Ceased notice at 4:45 a.m. on Dec. 30, then a new run from 7:15 a.m. with no Ceased notice by the last read
CSO_020 = """a 12-28 10:15 12-28 10:49|a 12-28 11:55 12-28 12:24|a 12-28 17:20 12-28 17:34|a 12-28 17:50 12-28 18:03
a 12-28 18:25 12-28 18:59|u 12-28 18:25 12-28 19:00|a 12-29 00:35 12-29 00:54|a 12-29 01:00 12-29 01:19
a 12-29 01:25 12-29 01:59|u 12-29 02:35 12-29 02:51|a 12-29 03:25 12-29 03:44|a 12-29 03:50 12-29 04:04
a 12-29 04:15 12-29 04:30|a 12-29 04:40 12-29 04:54|a 12-29 05:05 12-29 05:19|a 12-29 05:30 12-29 05:44
a 12-29 05:55 12-29 06:09|a 12-29 06:20 12-29 06:34|a 12-29 06:45 12-29 06:59|a 12-29 07:10 12-29 07:24
a 12-29 07:35 12-29 07:49|a 12-29 08:00 12-29 08:14|a 12-29 08:20 12-29 08:39|a 12-29 08:45 12-29 09:03
a 12-29 09:10 12-29 09:29|a 12-29 09:35 12-29 09:54|a 12-29 10:00 12-29 10:44|u 12-29 10:05 12-29 10:44
a 12-29 10:25 12-29 10:44|u 12-29 10:25 12-29 10:44|a 12-29 10:55 12-29 11:09|a 12-29 11:15 12-29 11:34
a 12-29 11:40 12-29 11:59|a 12-29 12:10 12-29 12:24|a 12-29 12:35 12-29 12:49|a 12-29 13:00 12-29 13:14
a 12-29 13:25 12-29 13:39|a 12-29 13:55 12-29 14:09|a 12-29 14:20 12-29 14:34|a 12-29 14:45 12-29 14:59
a 12-29 15:15 12-29 15:29|a 12-29 15:40 12-29 15:54|a 12-29 16:05 12-29 16:19|a 12-29 16:35 12-29 16:49
a 12-29 17:00 12-29 17:15|a 12-29 17:25 12-29 17:39|a 12-29 17:55 12-29 18:09|a 12-29 18:25 12-29 18:39
u 12-29 18:30 12-29 18:39|a 12-29 18:50 12-29 19:04|a 12-29 19:20 12-29 19:34|a 12-29 19:50 12-29 19:59
a 12-29 20:15 12-29 20:29|a 12-29 20:45 12-29 20:59|a 12-29 21:15 12-29 21:29|a 12-29 21:40 12-29 21:54
a 12-29 22:15 12-29 22:44|a 12-29 22:40 12-29 22:49|a 12-29 23:10 12-29 23:19|a 12-30 00:40 12-30 00:49
c 12-30 04:45 12-30 05:03|a 12-30 07:15 12-30 08:29|u 12-30 07:15 12-30 08:29|a 12-30 08:25 12-30 08:59
a 12-30 08:55 12-30 09:09|a 12-30 09:30 12-30 09:40|a 12-30 10:00 12-30 10:14|a 12-30 10:30 12-30 10:44
a 12-30 11:05 12-30 11:34|a 12-30 11:40 12-30 11:49|a 12-30 12:10 12-30 12:19|a 12-30 12:45 12-30 13:24"""
STATE = {"a": "active", "u": "update", "c": "ceased"}


def sequence(loc: str, text: str, gal: int) -> list[dict]:
    out = []
    for item in text.replace("\n", "|").split("|"):
        st, d1, t1, d2, t2 = item.split()
        out.append(notice(loc, STATE[st], f"{d1} {t1}", gal, received=utc(f"{d2} {t2}")))
    return out


def shown(recs: list[dict]) -> list[dict]:
    """The records no other record replaces (the newest of each chain) and that are no one's duplicate."""
    parents = {r.get("parent_event_id") for r in recs}
    return [r for r in recs if r["event_id"] not in parents and not r.get("duplicate_of")]


def test_cso_020_dec_28_to_30_is_two_discharges_not_sixty_eight():
    recs = sequence("CSO 020", CSO_020, 190186)
    assert len(recs) == 72 and sum(r["raw"]["_notice_state"] == "ceased" for r in recs) == 1
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    recs = copy.deepcopy(recs)
    O.link_chains(recs)
    chains = {r["raw"]["_chain"] for r in recs}
    assert len(chains) == 2
    first = recs[0]["event_id"]
    run1 = [r for r in recs if r["raw"]["_chain"] == first]
    assert len(run1) == 61 and sum(r["raw"]["_notice_state"] == "active" for r in run1) == 55
    assert {r["started_at"] for r in run1} == {utc("12-28 10:15")}      # the Ceased notice takes it too
    # the platform-proven Ceased notice is held (owner 2026-11-27): the run's newest Active notice stays the record
    # shown, ongoing, with the run's first start and its own time kept apart
    assert meta["held_platform_only"] == 1
    tops = sorted(shown(out), key=lambda r: r["started_at"])
    assert len(tops) == 2 and all(r["status"] == "ongoing" for r in tops)
    a, b = tops
    assert a["started_at"] == utc("12-28 10:15") and a["raw"]["_notice_time"] == utc("12-30 00:40")
    assert a["raw"]["_started_at_basis"] == f"the time of the first notice we grouped for this outlet, {first}"
    assert a["raw"]["_link_basis"] == ("a later notice for this outlet, grouped with the earlier one: we received no "
                                       "end notice between them")
    assert b["started_at"] == utc("12-30 07:15") and b["raw"]["_notice_time"] == utc("12-30 12:45")
    # every notice stays: as the record shown or as a record it replaces
    assert len(out) == 71 and all(r["volume_gal"] is None for r in out)
    # linking again on the full record set the linking produced (the Ceased notice included) gives the same records
    again, _ = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    assert again == out


def test_a_notice_more_than_12_hours_after_the_chains_latest_starts_a_new_chain():
    a = notice("CSO 020", "active", "12-28 10:15", 190186, received=utc("12-28 10:20"))
    b = notice("CSO 020", "active", "12-28 22:15", 190186)          # 12 h after a's stated time: joins
    c = notice("CSO 020", "active", "12-29 10:16", 190186)          # 12 h 1 min after b: a new chain
    recs = [a, b, c]
    O.link_chains(recs)
    assert b["parent_event_id"] == a["event_id"] and b["started_at"] == utc("12-28 10:15")
    assert c["parent_event_id"] is None and c["raw"]["_chain"] == c["event_id"] and c["started_at"] == utc("12-29 10:16")
    assert "_notice_time" not in c["raw"]


def test_an_active_notice_after_a_ceased_notice_starts_a_new_chain():
    a = notice("CSO 020", "active", "12-28 10:15", 190186)
    c = notice("CSO 020", "ceased", "12-28 11:00", 190186)
    b = notice("CSO 020", "active", "12-28 11:30", 190186)
    recs = [a, c, b]
    O.link_chains(recs)
    assert c["parent_event_id"] == a["event_id"] and c["started_at"] == a["started_at"]
    assert b["parent_event_id"] is None and b["raw"]["_chain"] == b["event_id"]


def test_a_re_send_with_the_same_start_is_unchanged():
    a = notice("CSO 020", "active", "12-28 10:15", 190186)
    u = notice("CSO 020", "update", "12-28 10:15", 190186, received=utc("12-28 18:20"))
    O.link_chains([a, u])
    assert u["parent_event_id"] == a["event_id"] and u["started_at"] == a["started_at"]
    assert "_notice_time" not in u["raw"] and "re-send" in u["raw"]["_link_basis"]


# CSO 018, CSO 018B and CSO 018_1 on Dec. 5, 2026, and MassDEP's portal record HOL018 of that storm (start 2:05 a.m.)
DEC_5 = [("CSO 018", "a", "12-05 02:05", 294889), ("CSO 018_1", "a", "12-05 02:05", 419050),
         ("CSO 018B", "a", "12-05 02:10", 419050), ("CSO 018", "a", "12-05 04:00", 294889),
         ("CSO 018_1", "a", "12-05 04:00", 419050), ("CSO 018B", "a", "12-05 04:00", 419050),
         ("CSO 018", "a", "12-05 05:00", 294889), ("CSO 018_1", "c", "12-05 06:55", 294889),
         ("CSO 018B", "c", "12-05 07:15", 294889), ("CSO 018", "c", "12-05 09:15", 294889)]
HOL018 = {"event_id": "ma-massdep:b64c6b7f-58", "source_record_id": "b64c6b7f-58", "npdes_permit": PERMIT,
          "outfall_id": "HOL018", "started_at": "2026-12-05T02:05:00-05:00", "published_at": "2026-12-07T15:40:00-05:00",
          "parent_event_id": None, "status": "ended"}


def test_the_018_group_of_dec_5_is_three_chains_and_all_join_mass_deps_hol018():
    recs = [notice(loc, STATE[st], t, gal) for loc, st, t, gal in DEC_5]
    O.link_chains(recs)
    chains = {}
    for r in recs:
        chains.setdefault(r["raw"]["_chain"], set()).add(r["outfall_id"])
    assert sorted(len(v) for v in chains.values()) == [1, 1, 1] and len(chains) == 3     # one per location
    # each location's Ceased notice closes its own multi-notice run, with the run's first start
    for r in recs:
        if r["raw"]["_notice_state"] == "ceased":
            root = next(x for x in recs if x["event_id"] == r["raw"]["_chain"])
            assert r["started_at"] == root["started_at"] and r["parent_event_id"]
    assert O.link_portal(recs, [HOL018], PERMIT) == 10
    assert {r["duplicate_of"] for r in recs} == {HOL018["event_id"]}
    b = next(r for r in recs if r["outfall_id"] == "CSO 018B")
    assert "starts 5 min apart" in b["raw"]["_link_basis"]


def test_a_portal_family_takes_one_chain_per_location_never_two_storms_at_one():
    a = notice("CSO 018", "active", "12-05 02:05", 294889)
    c = notice("CSO 018", "ceased", "12-05 02:30", 294889)
    b = notice("CSO 018", "active", "12-05 03:00", 294889)         # after a Ceased notice: another chain, same location
    recs = [a, c, b]
    O.link_chains(recs)
    assert O.link_portal(recs, [HOL018], PERMIT) == 2
    assert a["duplicate_of"] == c["duplicate_of"] == HOL018["event_id"] and b["duplicate_of"] is None


def test_partly_treated_is_its_own_location():
    a = notice("CSO 009", "active", "12-28 10:15", 5246440, partly=True)
    b = notice("CSO 009", "active", "12-28 10:45", 5246440)
    O.link_chains([a, b])
    assert b["parent_event_id"] is None and b["raw"]["_chain"] == b["event_id"]


# ---------------------------------------------------------------- 3. the record, the linked notice and the export

def test_a_linked_notice_carries_its_outlet_and_average_and_no_volume():
    from build import status as S
    recs = [notice(loc, STATE[st], t, gal) for loc, st, t, gal in DEC_5]
    for r in recs:
        apply_average_volume(r)
    O.link_chains(recs)
    O.link_portal(recs, [HOL018], PERMIT)
    portal = {**HOL018, "source_id": "ma-massdep", "raw": {}}
    linked = S.linked_notices([portal] + recs, {r["event_id"]: r["duplicate_of"] for r in recs})[HOL018["event_id"]]
    assert len(linked) == 10 and {n["outfall_id"] for n in linked} == {"CSO 018", "CSO 018B", "CSO 018_1"}
    assert all(n["volume_gal"] is None and n["average_volume"]["years"] == 3 for n in linked)
    assert {n["average_volume"]["gallons"] for n in linked} == {294889, 419050}
    # the report tables' cell keeps the outlet and the average
    from export import build as X
    cell = X.linked_notices_cell(linked)
    assert cell[0]["outfall_id"] and cell[0]["average_volume"]["gallons"] in (294889, 419050)
    assert "volume_gal" not in cell[0]                    # None is left out of the cell


def test_the_detail_field_is_checked_like_a_rate():
    from export import detail as D
    r = notice("CSO 020", "active", "12-28 10:15", 190186)
    apply_average_volume(r)
    det = D.detail_of(r)
    assert det == {"average_volume": {"gallons": 190186, "text": "190,186", "years": 3, "method": METHOD}}
    assert D.cell_detail(det) == det
    for bad in ({"gallons": 0}, {"gallons": -5}, {"gallons": True}, {"gallons": "190186"},
                {"gallons": 10, "years": 0}, {"gallons": 10, "years": 2.5}, {"gallons": 10, "method": 7}):
        r["raw"]["average_volume"] = bad
        assert "average_volume" not in D.detail_of(r), bad
    r["raw"]["average_volume"] = {"gallons": 10}
    assert D.detail_of(r) == {"average_volume": {"gallons": 10}}          # years, text and method may be absent
    r["raw"]["average_volume"] = {"gallons": 10, "extra": "x"}
    assert "average_volume" not in D.detail_of(r)                         # an unknown key refuses the object


def test_a_linked_notices_average_texts_pass_the_records_redaction():
    from export import build as X

    class R:
        def note(self, v, swaps=()):
            return v.replace("Holyoke", "[name]")
    pl = {"linked_notices": [{"event_id": "x", "volume_text": "Holyoke", "average_volume": {
        "gallons": 5, "text": "5", "method": "Holyoke's sentence", "years": 3}}]}
    out = X.public_placement(pl, R())
    av = out["linked_notices"][0]["average_volume"]
    assert av == {"gallons": 5, "text": "5", "method": "[name]'s sentence", "years": 3}
    assert out["linked_notices"][0]["volume_text"] == "[name]"


def test_the_yearly_volume_chart_never_sums_an_average():
    import types

    from build import charts
    av = notice("CSO 020", "active", "12-28 10:15", 190186)
    apply_average_volume(av)
    real = notice("CSO 021B", "active", "12-28 11:15", 1000, method=None)
    apply_average_volume(real)
    for e in (av, real):
        e.update(water_slugs=["example"], ended_at=None, _basis="single",
                 _group=charts.GROUP_OF.get("cso", "other"))      # as charts.gather tags the events of a bucket
    b = charts.Bucket("discharger", "example")
    b.state = "MA"
    b.events = [av, real]
    waters = {"example": {"slug": "example", "name": "Example River", "kind": "river", "state": "MA"}}
    data = types.SimpleNamespace(history={}, status={}, waters=waters, by_id={e["event_id"]: e for e in b.events},
                                 dropped={}, effective={}, placements={}, now=NOW, rules={}, events=b.events,
                                 dischargers={})
    b.cov = {"ma-holyoke-everbridge"}
    spans = {"ma-holyoke-everbridge": (datetime(2026, 11, 17, tzinfo=UTC), NOW)}
    doc = charts.build_entity(b, data, spans, {}, "Example")
    vol = doc["charts"]["volume_by_year"]
    assert vol["series"][0]["values"][-1] == 1000 and vol["events_with_volume"] == 1
    assert vol["events_without_volume"] == 1


def test_the_newest_notice_keeps_its_own_seven_days_of_red_with_the_runs_first_start():
    """A chain gives the newest notice the run's first start; the ongoing windows still count from the notice's own
    time (build.status.latest_start_for_windows), so no discharge goes from red to end not confirmed sooner than
    when each notice stood as a record of its own."""
    from build import status as S
    recs = sequence("CSO 020", CSO_020, 190186)
    out, _ = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    a = next(r for r in shown(out) if r["started_at"] == utc("12-28 10:15"))
    a = {**a, "water_slugs": ["connecticut-river-ma"]}
    rules = S.load_rules()
    later = datetime(2027, 1, 5, 12, 0, tzinfo=UTC)          # 7 days after Dec. 28, within 7 days of Dec. 30
    ivs = S.event_intervals(a, "MA", later, rules=rules)
    red = [iv for iv in ivs if iv["color"] == "red"]
    z = lambda d: d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M")      # noqa: E731
    assert red and z(red[0]["start"]) == "2026-12-28T15:15"
    assert z(red[0]["end"]) == "2027-01-06T05:40"             # Dec. 30 00:40 Holyoke time plus 7 days
    assert red[0]["rule_applied"]["start_bound"]["basis"] == S.NOTICE_TIME_BASIS
    plain = {**a, "raw": {k: v for k, v in a["raw"].items() if k != "_notice_time"}}
    assert z([iv for iv in S.event_intervals(plain, "MA", later, rules=rules) if iv["color"] == "red"][0]["end"]) \
        == "2027-01-04T15:15"                                # what the first start alone would give


# ---------------------------------------------------------------- 4. notices after the end in MassDEP's record

def portal_hol020(**kw) -> dict:
    """MassDEP's Initial-Ceased report of a CSO 020 overflow of Dec. 28, published (its end bound) Dec. 29 06:00."""
    return {"event_id": "ma-massdep:p20", "source_record_id": "p20", "npdes_permit": PERMIT, "outfall_id": "HOL020",
            "started_at": "2026-12-28T10:15:00-05:00", "published_at": "2026-12-29T06:00:00-05:00",
            "parent_event_id": None, "status": "ended", "time_precision": "bound",
            "raw": {"_ended_before": "2026-12-29T06:00:00-05:00"}, **kw}


def run_020(times: list[str]) -> list[dict]:
    return [notice("CSO 020", "active", t, 190186) for t in times]


def test_notices_after_the_portal_records_end_stand_as_their_own_chain():
    recs = run_020(["12-28 10:15", "12-28 17:20", "12-28 23:00", "12-29 06:30", "12-29 07:00"])
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {"ma-massdep": [portal_hol020()]}, NOW, None)
    by = {r["raw"].get("_notice_time") or r["started_at"]: r for r in out}
    early = [by[utc(t)] for t in ("12-28 10:15", "12-28 17:20", "12-28 23:00")]
    assert all(r["duplicate_of"] == "ma-massdep:p20" for r in early) and meta["linked_to_portal"] == 3
    a, b = by[utc("12-29 06:30")], by[utc("12-29 07:00")]
    assert a["duplicate_of"] is None and a["parent_event_id"] is None and a["raw"]["_chain"] == a["event_id"]
    assert a["started_at"] == utc("12-29 06:30") and "_notice_time" not in a["raw"]
    assert a["raw"]["_link_basis"] == "a notice for this outlet after the end in MassDEP's record"
    assert b["parent_event_id"] == a["event_id"] and b["raw"]["_chain"] == a["event_id"]
    assert b["started_at"] == utc("12-29 06:30") and b["raw"]["_notice_time"] == utc("12-29 07:00")
    tops = shown(out)
    assert [t["event_id"] for t in tops] == [b["event_id"]] and b["status"] == "ongoing"
    # red from its own time (build.status counts the windows from the notice's own time)
    from build import status as S
    later = datetime(2027, 1, 5, 12, 0, tzinfo=UTC)
    red = [iv for iv in S.event_intervals({**b, "water_slugs": ["connecticut-river-ma"]}, "MA", later,
                                          rules=S.load_rules()) if iv["color"] == "red"]
    assert red[0]["end"].astimezone(UTC).strftime("%Y-%m-%dT%H:%M") == "2027-01-05T12:00"   # Dec. 29 07:00 + 7 d
    # linking again on the full record set the linking produced gives the same records (build_list's returned
    # records are not an input: each run links the inbox's records)
    full = copy.deepcopy(recs)
    O.link_chains(full)
    O.link_portal(full, [portal_hol020()], PERMIT)
    again, _ = O.build_list("holyoke", SPEC, entries(full), {"ma-massdep": [portal_hol020()]}, NOW, None)
    assert again == out


def test_a_run_wholly_before_the_bound_all_joins():
    recs = run_020(["12-28 10:15", "12-28 11:55", "12-28 20:00", "12-29 05:59"])
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {"ma-massdep": [portal_hol020()]}, NOW, None)
    assert meta["linked_to_portal"] == 4 and all(r["duplicate_of"] == "ma-massdep:p20" for r in out)


def test_an_ongoing_portal_record_or_one_with_no_end_and_no_bound_takes_every_notice():
    for p in (portal_hol020(status="ongoing", time_precision="minute", raw={}),
              portal_hol020(time_precision="minute", raw={})):
        recs = run_020(["12-28 10:15", "12-28 20:00", "12-29 06:30", "12-29 07:00"])
        out, meta = O.build_list("holyoke", SPEC, entries(recs), {"ma-massdep": [p]}, NOW, None)
        assert meta["linked_to_portal"] == 4 and all(r["duplicate_of"] == "ma-massdep:p20" for r in out)


def test_a_stated_end_is_used_before_the_bound():
    p = portal_hol020(ended_at="2026-12-28T18:00:00-05:00", time_precision="minute")
    recs = run_020(["12-28 10:15", "12-28 17:20", "12-28 19:00"])
    out, _ = O.build_list("holyoke", SPEC, entries(recs), {"ma-massdep": [p]}, NOW, None)
    assert [r["duplicate_of"] is None for r in out] == [False, False, True]


# ---------------------------------------------------------------- Astra review 2026-12-30

def test_p1_1_a_late_delivered_active_notice_never_absorbs_a_later_discharge():
    """Active stating Dec. 1 10:00 but received Dec. 10; Active stating and received Dec. 5 10:00; MassDEP's family
    runs Dec. 1 to Dec. 6: the Dec. 5 notice stands, ongoing."""
    a = notice("CSO 020", "active", "12-01 10:00", 190186, received=utc("12-10 10:00"))
    b = notice("CSO 020", "active", "12-05 10:00", 190186)
    p = portal_hol020(started_at="2026-12-01T10:00:00-05:00", published_at="2026-12-06T10:00:00-05:00",
                      raw={"_ended_before": "2026-12-06T10:00:00-05:00"})
    out, meta = O.build_list("holyoke", SPEC, entries([a, b]), {"ma-massdep": [p]}, NOW, None)
    got = {r["raw"]["_inbound_id"]: r for r in out}
    assert got[a["raw"]["_inbound_id"]]["duplicate_of"] == p["event_id"]
    bb = got[b["raw"]["_inbound_id"]]
    assert bb["duplicate_of"] is None and bb["parent_event_id"] is None and bb["status"] == "ongoing"
    assert bb["started_at"] == utc("12-05 10:00")


def test_p1_1_a_late_received_plain_active_does_not_stretch_a_chain():
    a = notice("CSO 020", "active", "12-28 10:00", 190186, received=utc("12-29 09:00"))
    b = notice("CSO 020", "active", "12-29 08:00", 190186)          # 22 h after a's stated time
    O.link_chains([a, b])
    assert b["parent_event_id"] is None and b["raw"]["_chain"] == b["event_id"]


def test_p1_1_an_updates_receipt_still_holds_a_chain_open():
    a = notice("CSO 020", "active", "12-28 10:00", 190186)
    u = notice("CSO 020", "update", "12-28 10:00", 190186, received=utc("12-28 18:00"))
    b = notice("CSO 020", "active", "12-29 05:00", 190186)          # 19 h after the start, 11 h after the update
    O.link_chains([a, u, b])
    assert b["parent_event_id"] == u["event_id"] and b["started_at"] == utc("12-28 10:00")


def test_p1_1_a_receipt_minutes_before_the_stated_time_is_harmless():
    a = notice("CSO 020", "active", "12-28 10:00", 190186)
    u = notice("CSO 020", "update", "12-28 18:00", 190186, received=utc("12-28 17:57"))
    b = notice("CSO 020", "active", "12-29 05:30", 190186)
    O.link_chains([a, u, b])
    assert u["parent_event_id"] == a["event_id"] and b["parent_event_id"] == u["event_id"]


def test_an_update_received_after_mass_deps_end_stands_with_the_later_notices():
    a = notice("CSO 020", "active", "12-28 10:15", 190186)
    u = notice("CSO 020", "update", "12-28 10:15", 190186, received=utc("12-29 06:20"))   # after the bound 06:00
    b = notice("CSO 020", "active", "12-29 06:40", 190186)
    out, _ = O.build_list("holyoke", SPEC, entries([a, u, b]), {"ma-massdep": [portal_hol020()]}, NOW, None)
    got = {r["raw"]["_inbound_id"]: r for r in out}
    assert got[a["raw"]["_inbound_id"]]["duplicate_of"] == "ma-massdep:p20"
    uu, bb = got[u["raw"]["_inbound_id"]], got[b["raw"]["_inbound_id"]]
    assert uu["duplicate_of"] is None and uu["parent_event_id"] is None
    assert uu["raw"]["_link_basis"] == O.AFTER_PORTAL_END_BASIS and bb["parent_event_id"] == uu["event_id"]
    assert bb["duplicate_of"] is None and bb["status"] == "ongoing"


def test_p1_2_an_operator_proven_ceased_notice_ends_the_whole_run_a_platform_one_is_held():
    """Declined finding, the intended behaviour: Active 10:00, Active 12:00, Ceased 13:00, no portal record."""
    def run(trust):
        a = notice("CSO 020", "active", "12-28 10:00", 190186)
        b = notice("CSO 020", "active", "12-28 12:00", 190186)
        c = notice("CSO 020", "ceased", "12-28 13:00", 190186, trust=trust)
        return O.build_list("holyoke", SPEC, entries([a, b, c]), {}, NOW, None)
    out, meta = run("operator")
    tops = shown(out)
    assert len(tops) == 1 and tops[0]["raw"]["_notice_state"] == "ceased" and tops[0]["status"] == "ended"
    assert tops[0]["started_at"] == utc("12-28 10:00") and meta["held_platform_only"] == 0
    out, meta = run("platform")
    tops = shown(out)
    assert len(tops) == 1 and tops[0]["status"] == "ongoing" and meta["held_platform_only"] == 1
    assert tops[0]["raw"]["_notice_time"] == utc("12-28 12:00")


def test_p2_5_a_chain_wholly_after_the_end_leaves_the_family_free():
    """MassDEP start 10:00, end 10:15; chains at 9:00 and 10:30 parted by a Ceased notice: the 9:00 chain joins."""
    p = portal_hol020(started_at="2026-12-28T10:00:00-05:00", ended_at="2026-12-28T10:15:00-05:00",
                      time_precision="minute", raw={})
    a = notice("CSO 020", "active", "12-28 09:00", 190186)
    c = notice("CSO 020", "ceased", "12-28 09:30", 190186, trust="operator")
    b = notice("CSO 020", "active", "12-28 10:30", 190186)
    recs = [a, c, b]
    O.link_chains(recs)
    assert O.link_portal(recs, [p], PERMIT) == 2
    assert a["duplicate_of"] == c["duplicate_of"] == p["event_id"] and b["duplicate_of"] is None
    assert b["parent_event_id"] is None and "_link_basis" not in b["raw"]


def test_p2_5_a_rejected_nearest_family_lets_the_chain_try_the_next():
    near = portal_hol020(event_id="ma-massdep:near", source_record_id="near",
                         started_at="2026-12-28T10:30:00-05:00", ended_at="2026-12-28T10:35:00-05:00",
                         time_precision="minute", raw={})
    far = portal_hol020(event_id="ma-massdep:far", source_record_id="far",
                        started_at="2026-12-28T12:00:00-05:00", status="ongoing", time_precision="minute", raw={})
    a = notice("CSO 020", "active", "12-28 11:00", 190186)
    recs = [a]
    O.link_chains(recs)
    assert O.link_portal(recs, [near, far], PERMIT) == 1 and a["duplicate_of"] == "ma-massdep:far"


def test_p2_7_a_recognised_average_always_leaves_the_volume_and_only_a_figure_above_zero_is_carried():
    for gal, text in ((0, "0"), (None, "about two"), (None, None)):
        r = notice("CSO 020", "active", "12-28 10:15", 1)
        r.update(volume_gal=gal, volume_text=text)
        assert apply_average_volume(r) == "average_no_figure"
        assert (r["volume_gal"], r["volume_text"], r["estimate_flag"]) == (None, None, "unknown")
        assert "average_volume" not in r["raw"]
        assert r["raw"].get("_average_figure_text") == (text if text else None)
        once = copy.deepcopy(r)
        assert apply_average_volume(r) == "average_no_figure" and r == once         # idempotent
    zero = notice("CSO 020", "active", "12-28 10:15", 1)
    zero.update(volume_gal=0, volume_text="0")
    out, meta = O.build_list("holyoke", SPEC, entries([zero, notice("CSO 020", "active", "12-28 10:30", 190186)]),
                             {}, NOW, None)
    assert meta["averages_without_figure"] == 1 and meta["average_volumes"] == 1
    assert meta["volumes_without_average_method"] == 0 and all(r["volume_gal"] is None for r in out)


BAD_AVERAGES = [{"gallons": float("inf")}, {"gallons": float("nan")}, {"gallons": 10, "years": "3"},
                {"gallons": 10, "method": {"x": 1}}, {"gallons": 0}, {"gallons": True}, {"gallons": 10, "years": 0},
                {"gallons": 10, "zzz": 1}, "190186", None]


def test_p2_8_one_validator_refuses_a_bad_average_whole_on_every_path():
    from build import status as S
    from common import checked_average_volume
    from export import build as X
    from export import csv as C
    from export import detail as D
    for bad in BAD_AVERAGES:
        assert checked_average_volume(bad) is None, bad
        r = notice("CSO 020", "active", "12-28 10:15", 190186)
        r.update(volume_gal=None, volume_text=None)
        r["raw"]["average_volume"] = bad
        assert "average_volume" not in D.detail_of(r), bad                            # the detail field
        keep = {"event_id": "ma-massdep:k", "source_id": "ma-massdep", "raw": {}}
        (n,) = S.linked_notices([keep, r], {r["event_id"]: keep["event_id"]})[keep["event_id"]]
        assert n["average_volume"] is None, bad                                       # the status build's notice
        cell = X.linked_notices_cell([{"event_id": "x", "average_volume": bad}])
        assert "average_volume" not in cell[0], bad                                   # the export's cell
        assert C.average_of({"linked_notices": [{"event_id": "x", "average_volume": bad}]}) == {}, bad
        assert C.average_of({"detail": {"average_volume": bad}}) == {}, bad
    good = {"gallons": 190186, "text": "190,186", "years": 3, "method": METHOD}
    assert checked_average_volume(good) == good


# ---------------------------------------------------------------- P1-3: records kept by a failed read

def _old_holyoke_file(path):
    """An events file written before 2026-12-30: the notice's average as the volume."""
    import json
    r = notice("CSO 020", "active", "12-28 10:15", 190186)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"source_id": "ma-holyoke-everbridge", "ok": True, "last_ok_at": "2026-12-30T10:00:00Z",
                                "meta": {}, "count": 1, "records": [r]}))
    return r


def _old_springfield_file(path):
    import json

    from ingest import ma_springfield_aquasight as SA
    r = {"event_id": "ma-springfield-aquasight:70970", "source_id": SA.SOURCE_ID, "volume_gal": 2009573,
         "volume_text": "2,009,573 gallons", "estimate_flag": "estimated", "status": "ended",
         "raw": {"volume_method": SA.VOLUME_METHOD, "volume_basis": "the map's average for this outfall"}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"source_id": SA.SOURCE_ID, "ok": True, "last_ok_at": "2026-12-30T10:00:00Z",
                                "meta": {}, "count": 3,
                                "records": [r, dict(r, event_id="x:2"), dict(r, event_id="x:3")]}))


def _check_kept(doc, why_words):
    assert doc["ok"] is False and why_words in doc["error"] and doc["last_ok_at"] == "2026-12-30T10:00:00Z"
    for r in doc["records"]:
        assert r["volume_gal"] is None and r["volume_text"] is None and r["estimate_flag"] == "unknown"
        assert r["raw"]["average_volume"]["gallons"] > 0


def test_p1_3_a_holyoke_list_that_keeps_its_records_writes_them_with_the_average_apart(tmp_path, monkeypatch):
    import json

    import inbox
    lists = {"holyoke": SPEC}
    monkeypatch.setattr(O, "ma_context", lambda lists: {})
    path = tmp_path / "ma-holyoke-everbridge.json"
    _old_holyoke_file(path)
    assert O.run(lists, tmp_path, now=NOW, reader=lambda key: (None, inbox.ABSENT)) == 1      # no file
    _check_kept(json.loads(path.read_text()), "no file from the mail feed")
    # a linking failure keeps the records the same way
    _old_holyoke_file(path)
    doc = {"schema": 1, "list_id": "holyoke", "source_id": "ma-holyoke-everbridge", "ok": True, "error": None,
           "stats": {}, "written_at": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), "entries": []}

    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(O, "build_list", boom)
    assert O.run(lists, tmp_path, now=NOW, reader=lambda key: (doc, None)) == 1
    _check_kept(json.loads(path.read_text()), "could not be linked")


def test_p1_3_springfields_map_records_kept_by_a_failed_read_carry_the_average_apart(tmp_path, monkeypatch):
    import json

    from ingest import ma_springfield_aquasight as SA
    out = tmp_path / f"{SA.SOURCE_ID}.json"
    row = {"id": 1, "asset": "CSO010", "start_timestamp": "2026-12-28 10:00:00", "end_timestamp": None}
    cases = [("empty log", [], "answered no rows"),
             ("shrunken log", [row], "records held"),     # one row against three held
             ]
    for name, log, words in cases:
        _old_springfield_file(out)
        assert SA.run([], [], log, NOW, events_dir=tmp_path, out=out, ctx={})[0] == 1, name
        _check_kept(json.loads(out.read_text()), words)
    # too many rows that do not build
    _old_springfield_file(out)
    monkeypatch.setattr(SA, "to_record", lambda *a, **k: (_ for _ in ()).throw(ValueError("x")))
    assert SA.run([], [], [row, dict(row, id=2)], NOW, events_dir=tmp_path, out=out, ctx={})[0] == 1
    _check_kept(json.loads(out.read_text()), "did not build")
    # the fetch fails
    _old_springfield_file(out)
    monkeypatch.setattr(SA, "fetch_all", lambda sess, now: (_ for _ in ()).throw(RuntimeError("down")))
    assert SA.live(None, NOW, events_dir=tmp_path, ctx={}) == 1
    doc = json.loads(out.read_text())
    assert doc["ok"] is False and all(r["volume_gal"] is None and r["raw"]["average_volume"] for r in doc["records"])


# ---------------------------------------------------------------- P2-6: days of activity unchanged by chaining

def test_p2_6_rain_history_days_coverage_and_notices_are_those_of_each_notice():
    from datetime import date

    from build import rain_history as RH
    from build import rain_likely as RL
    recs = sequence("CSO 020", CSO_020, 190186)
    before = [r for r in copy.deepcopy(recs) if r["raw"]["_notice_state"] != "ceased"]   # each notice its own record
    for r in before:
        apply_average_volume(r)
    after, _ = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    assert {r["started_at"] for r in after} == {utc("12-28 10:15"), utc("12-30 07:15")}       # the rewrite happened

    def days(rs):
        spans = RH.report_spans(rs, lambda r: r.get("npdes_permit"))[PERMIT]
        return sorted({s["first"] + __import__("datetime").timedelta(days=i)
                       for s in spans for i in range((s["last"] - s["first"]).days + 1)})
    assert days(after) == days(before) and days(before)[:2] == [date(2026, 12, 28), date(2026, 12, 29)]
    today = date(2026, 12, 31)
    assert RH.source_coverage(after, today) == RH.source_coverage(before, today) == date(2026, 12, 30)
    starts = lambda rs: sorted(t for t, _ in RL.discharge_starts(rs)[PERMIT])      # noqa: E731
    assert starts(after) == starts(before)


# ---------------------------------------------------------------- Astra pass 2

def _resolved(out):
    """The records the status build shows: no duplicate, not superseded (build.status.resolve_revisions)."""
    from build import status as S
    by_id = {r["event_id"]: r for r in out}
    superseded, _ = S.resolve_revisions(out, by_id)
    return [r for r in out if not r.get("duplicate_of") and r["event_id"] not in superseded]


def test_pass2_p1_a_joining_notice_never_replaces_a_kept_out_update():
    """Active A 10:00; update U restating 10:00, received 18:00; Active B 11:00; MassDEP 10:00 to 12:00. U is kept
    out (its receipt is after the end), B joins: B must not keep U as its parent."""
    from build import status as S
    p = portal_hol020(started_at="2026-12-28T10:00:00-05:00", ended_at="2026-12-28T12:00:00-05:00",
                      time_precision="minute", raw={})
    a = notice("CSO 020", "active", "12-28 10:00", 190186)
    u = notice("CSO 020", "update", "12-28 10:00", 190186, received=utc("12-28 18:00"))
    b = notice("CSO 020", "active", "12-28 11:00", 190186)
    out, _ = O.build_list("holyoke", SPEC, entries([a, u, b]), {"ma-massdep": [p]}, NOW, None)
    got = {r["raw"]["_inbound_id"]: r for r in out}
    aa, uu, bb = (got[x["raw"]["_inbound_id"]] for x in (a, u, b))
    assert aa["duplicate_of"] == bb["duplicate_of"] == p["event_id"] and uu["duplicate_of"] is None
    assert bb["parent_event_id"] == aa["event_id"] and uu["parent_event_id"] is None
    shown_ = _resolved(out)
    assert [r["event_id"] for r in shown_] == [uu["event_id"]] and uu["status"] == "ongoing"
    later = datetime(2026, 12, 28, 23, 30, tzinfo=UTC)               # 18:30 Holyoke time, after the receipt
    red = [iv for iv in S.event_intervals({**uu, "water_slugs": ["connecticut-river-ma"]}, "MA", later,
                                          rules=S.load_rules()) if iv["color"] == "red"]
    assert red and red[0]["start"] <= datetime(2026, 12, 28, 23, 0, tzinfo=UTC) <= red[0]["end"]   # red at receipt


def test_pass2_p1_kept_out_notices_at_the_tail_and_on_both_sides_of_a_joining_one():
    from build import status as S  # noqa: F401
    p = portal_hol020(started_at="2026-12-28T10:00:00-05:00", ended_at="2026-12-28T12:00:00-05:00",
                      time_precision="minute", raw={})
    # tail: A 10:00, B 11:00 join; C 12:30, D 13:00 kept out
    recs = run_020(["12-28 10:00", "12-28 11:00", "12-28 12:30", "12-28 13:00"])
    out, _ = O.build_list("holyoke", SPEC, entries(recs), {"ma-massdep": [p]}, NOW, None)
    tops = _resolved(out)
    assert len(tops) == 1 and tops[0]["raw"].get("_notice_time") == utc("12-28 13:00")
    assert tops[0]["started_at"] == utc("12-28 12:30")
    # two kept-out updates on both sides of a joining Active: A 10:00; U1 (10:00, received 13:00); B 11:00;
    # U2 (11:00, received 14:00); every joining notice's parent joins, every kept-out one's is kept out
    a = notice("CSO 020", "active", "12-28 10:00", 190186)
    u1 = notice("CSO 020", "update", "12-28 10:00", 190186, received=utc("12-28 13:00"))
    b = notice("CSO 020", "active", "12-28 11:00", 190186)
    u2 = notice("CSO 020", "update", "12-28 11:00", 190186, received=utc("12-28 14:00"))
    out, _ = O.build_list("holyoke", SPEC, entries([a, u1, b, u2]), {"ma-massdep": [p]}, NOW, None)
    by = {r["event_id"]: r for r in out}
    for r in out:
        par = by.get(r.get("parent_event_id"))
        if par is not None:
            assert bool(par.get("duplicate_of")) == bool(r.get("duplicate_of")), r["event_id"]
    tops = _resolved(out)
    assert len(tops) == 1 and tops[0]["raw"]["_notice_state"] == "update" and tops[0]["status"] == "ongoing"
    assert sum(bool(r.get("duplicate_of")) for r in out) == 2


def test_pass2_p2_the_negative_12_hour_boundary_and_latest_stays_the_maximum():
    """Active Dec. 28 10:00; an update restating it, received Dec. 29 10:00 (the chain's latest moment); an Active
    stating Dec. 28 22:00 is exactly 12 hours before it and joins; one stating 21:59:59 starts its own chain. After the
    22:00 notice (an earlier moment) the latest stays Dec. 29 10:00, so an Active of Dec. 29 21:00 (11 hours after it,
    23 hours after 22:00) still joins."""
    def chain(t, then=None):
        a = notice("CSO 020", "active", "12-28 10:00", 190186)
        u = notice("CSO 020", "update", "12-28 10:00", 190186, received=utc("12-29 10:00"))
        x = notice("CSO 020", "active", "12-28 10:00", 190186)
        x["started_at"] = t
        recs = [a, u, x] + ([notice("CSO 020", "active", then, 190186)] if then else [])
        O.link_chains(recs)
        return recs
    a, u, x, y = chain(utc("12-28 22:00"), "12-29 21:00")
    assert u["parent_event_id"] == a["event_id"] and x["parent_event_id"] == u["event_id"]    # exactly minus 12 h
    assert y["parent_event_id"] == x["event_id"] and y["raw"]["_chain"] == a["event_id"]       # latest kept its max
    a, u, z = chain("2026-12-29T02:59:59Z")                              # 21:59:59 Holyoke time: 12 h 1 s before
    assert z["parent_event_id"] is None and z["raw"]["_chain"] == z["event_id"]
