"""The shared-file part of the consent-decree readers (W/shared-files.patch of wave 5): both sources get the
site's 72-hour caution for a day-only record with no end, and a JXN Water overflow stopped within the one month that
lists it gets our estimated end (start + the month's estimated duration), labelled as ours."""
import json
from pathlib import Path

from export import estimates as E
from ingest import ga_dekalb_cd_quarterly as G, ms_jxn_sewer_quarterly as M
from test_ingest_ms_jxn_sewer import by_loc, recs

ROOT = Path(__file__).resolve().parents[2]


def test_both_sources_have_the_day_start_caution():
    rules = json.loads((ROOT / "data" / "rules.json").read_text())
    assert {M.SOURCE_ID, G.SOURCE_ID} <= set(rules["unresolved"]["day_start_caution"]["sources"])


def test_our_estimated_end_for_a_one_month_stopped_overflow():
    r = recs("q3_2026")
    mel = by_loc(r, "100 MELWOOD PL")[0]                 # 7/24/26 7:31 AM, 0.30 days, stopped
    est = E.end_estimate_of(mel)
    assert est["at"] == "2026-07-24T14:43:00-05:00" and est["precision"] == "minute"
    assert est["basis"].startswith("We added") and est["inputs"]["duration_field_unit"] == "days"
    assert mel["ended_at"] is None and mel["status"] == "ended"           # the record itself is unchanged
    # an overflow over several months, or one still ongoing, gets none
    assert E.end_estimate_of(by_loc(r, "100 W FRONTAGE RD")[0]) is None
    assert E.end_estimate_of(by_loc(r, "LIVINGSTON ST")[0]) is None


def test_no_estimated_end_when_the_start_lies_outside_the_month():
    """Finding 7: the month's estimated duration gives an end only for a start inside that month (a July row whose
    start is in June gives none)."""
    import json as _json
    mel = by_loc(recs("q3_2026"), "100 MELWOOD PL")[0]
    assert E.end_estimate_of(mel) is not None
    other = _json.loads(_json.dumps(mel))
    other["raw"]["months"][0]["month"] = "2026-08"
    assert E.end_estimate_of(other) is None
