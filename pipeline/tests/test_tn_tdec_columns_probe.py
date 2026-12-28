"""The columns probe of TDEC's complaint list (ingest/tn_tdec_page_probe.py, probe=tn-columns): one request for the
list's report page by the reader's route, a second only for another report the page gives a documented address for,
never a third; labels only, fixed words at every stop.

The report page here is invented: the APEX interactive report's markup with made-up headers, cells, report names and
settings (names like Example Hollow Farm, telephone numbers in 555). Nothing in it is TDEC's.
Run from pipeline/: python -m pytest tests/test_tn_tdec_columns_probe.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from requests.structures import CaseInsensitiveDict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import http_fallback as HF  # noqa: E402
from ingest import tn_tdec_complaints_animal_waste as R  # noqa: E402
from ingest import tn_tdec_page_probe as P  # noqa: E402
from tests.test_tn_tdec_page_probe import Host, Resp, _isolated  # noqa: E402,F401  (the autouse isolation)

BASE = "https://dataviewers.tdec.tn.gov/dataviewers/"
REPORT_FINAL = BASE + "f?p=2005:34250:5000000000003::NO:RIR:IR_ROWFILTER:Ag"
OTHER_FINAL = BASE + "f?p=2005:34250:5000000000003:IR_REPORT_EXAMPLE_ALT"
CELLS = ["Example Hollow Farm", "Exampleton", "(555) 555-0142", "Example Status Word", "Pat Example"]


def report_page(*, headers=("ID", "Site", "County", "Status", "Example Hollow Farm"), settings="", alias=False,
                actions=True, reports=(("Default", "1. Primary Report", True), ("Default", "2. Example Alt Report", False))):
    ths = "".join(f'<th class="a-IRR-header u-tC" id="h{i}"><a class="a-IRR-headerLink">{h}</a></th>'
                  for i, h in enumerate(headers))
    tds = "".join(f"<td>{c}</td>" for c in CELLS)
    opts = "".join(f'<optgroup label="{g}"><option {"selected" if s else ""} value="9{i}">{o}</option></optgroup>'
                   for i, (g, o, s) in enumerate(reports))
    link = (alias if isinstance(alias, str) else
            '<a href="f?p=2005:34250:5000000000003:IR_REPORT_EXAMPLE_ALT">Example Alt Report</a>') if alias else ""
    act = '<button class="a-IRR-button a-IRR-button--actions">Actions</button>' if actions else ""
    script = (f"<script>apex.jQuery('#R1').interactiveReport({settings});</script>" if settings else
              "<script>var x = {\"ajaxIdentifier\": \"SECRETTOKENVALUE\"};</script>")
    return (f"<html><head><title>Example title Pat Example</title></head><body>{act}"
            f'<select id="DWR_COMPLAINTS_saved_reports" name="p_accept_processing">{opts}</select>{link}'
            f"<table><thead><tr>{ths}</tr></thead><tbody><tr>{tds}</tr></tbody></table>{script}</body></html>")


def run(capsys, *answers, monkeypatch):
    host = Host(monkeypatch, *answers)
    rc = P.main(["columns"])
    lines = capsys.readouterr().out.splitlines()
    assert all(ln.startswith(P.COLUMNS_PREFIX + " ") for ln in lines)
    return rc, [ln[len(P.COLUMNS_PREFIX) + 1:] for ln in lines], host.calls


def ok(page: str, url: str = REPORT_FINAL) -> Resp:
    return Resp(page.encode("utf-8"), url=url)


def test_one_request_by_the_readers_route_prints_labels_and_the_known_csv_columns(monkeypatch, capsys):
    settings = '{"selectColumns": true, "download": {"formats": ["CSV", "HTML"]}, "ajaxIdentifier": "SECRETTOKENVALUE"}'
    rc, out, calls = run(capsys, ok(report_page(settings=settings)), monkeypatch=monkeypatch)
    assert rc == 0 and len(calls) == 1
    assert calls[0]["url"] == R.page_url("window") and calls[0]["residential"] is False
    assert calls[0]["headers"] == R.HEADERS and calls[0]["source_id"] == R.SOURCE_ID
    text = "\n".join(out)
    assert "known from the daily read, not asked: the CSV's columns: " + ", ".join(R.COLUMNS) in text
    assert "report page: HTTP 200," in text and "route direct" in text
    assert "report page: 5 visible column headers" in text
    for h in ("ID", "Site", "County", "Status"):
        assert f"  column: {h}" in out
    assert "  column: [withheld: holds a value the page shows]" in out        # a header that equals a cell
    assert "report page: column chooser entry: present" in out
    assert "report page: saved or alternative reports listed: 2" in out
    assert "  report: Primary Report (group: Default) (the one shown)" in out
    assert "  report: Example Alt Report (group: Default)" in out
    assert "report page: download formats named: CSV, HTML" in out
    assert "report page: a list of the report's columns beyond the visible ones: none in the settings" in out
    assert any("the column chooser's own call" in ln and "not made" in ln for ln in out)
    assert any("links none of them by name" in ln and "not asked" in ln for ln in out)
    for v in CELLS + ["SECRETTOKENVALUE", "Pat Example", "5000000000003"]:
        assert v not in text, v


@pytest.mark.parametrize("settings,words", [
    ('{"selectColumns": false}', "absent"),
    ('{"rowsPerPage": true}', "not determinable"),
    ("", "not determinable"),
])
def test_the_chooser_entry_in_fixed_words(monkeypatch, capsys, settings, words):
    rc, out, _ = run(capsys, ok(report_page(settings=settings)), monkeypatch=monkeypatch)
    assert f"report page: column chooser entry: {words}" in out


def test_no_actions_menu_means_no_chooser(monkeypatch, capsys):
    rc, out, _ = run(capsys, ok(report_page(actions=False)), monkeypatch=monkeypatch)
    assert "report page: column chooser entry: absent" in out


def test_a_column_list_in_the_reports_settings_is_printed_as_labels(monkeypatch, capsys):
    settings = ('{"columns": [{"id": "1", "label": "Site"}, {"id": "2", "label": "Example Hidden Field"}, '
                '{"id": "3", "heading": "Pat Example"}, {"id": "4", "label": "Field 9"}]}')
    rc, out, _ = run(capsys, ok(report_page(settings=settings)), monkeypatch=monkeypatch)
    assert "report page: a list of the report's columns in its settings: 4" in out
    assert "  listed column: Example Hidden Field" in out
    assert "  listed column: [withheld: holds a value the page shows]" in out
    assert "  listed column: [withheld: holds a digit]" in out


def test_another_report_with_a_documented_address_is_the_second_and_last_request(monkeypatch, capsys):
    other = report_page(headers=("ID", "Well", "County"), alias=True)
    rc, out, calls = run(capsys, ok(report_page(alias=True)), ok(other, OTHER_FINAL), monkeypatch=monkeypatch)
    assert rc == 0 and len(calls) == 2
    assert calls[1]["url"] == BASE + "f?p=2005:34250:5000000000003:IR_REPORT_EXAMPLE_ALT"
    assert calls[1]["residential"] is False
    assert "other report: 3 visible column headers" in out and "  column: Well" in out
    assert out[-1] == "done: pages asked 2; requests made: 2"


def test_the_probe_can_never_make_a_third_request(monkeypatch, capsys):
    # both pages list another report with an address: still two pages, and the one() guard refuses a third
    page = report_page(alias=True)
    rc, out, calls = run(capsys, ok(page), ok(page, OTHER_FINAL), ok(page, OTHER_FINAL), monkeypatch=monkeypatch)
    assert len(calls) == 2
    assert P.COLUMNS_ASKS == 2


@pytest.mark.parametrize("answer,stop", [
    (Resp(b"", status=202, url=REPORT_FINAL), "challenge"),
    (Resp(b"<html>x</html>", headers={"x-amzn-waf-action": "challenge"}, url=REPORT_FINAL), "challenge"),
    (Resp(b'<html><input type="password"></html>', url=BASE + "f?p=2005:LOGIN:1"), "sign-in"),
    (Resp(b"", status=403, url=REPORT_FINAL), "refused"),
    (Resp(b"", status=500, url=REPORT_FINAL), "refused"),
    (Resp(b"<html></html>", url=BASE + "f?p=2005:34251:1"), "elsewhere"),
])
def test_each_stop_in_fixed_words_after_one_request(monkeypatch, capsys, answer, stop):
    rc, out, calls = run(capsys, answer, monkeypatch=monkeypatch)
    assert rc == 1 and len(calls) == 1
    assert any(P.STOPS_COLUMNS[stop].split(";")[0] in ln for ln in out), out
    assert out[-1].startswith("stopped: pages asked 1")


def test_a_bot_check_the_transport_raises_is_a_challenge_and_nothing_more_is_asked(monkeypatch, capsys):
    rc, out, calls = run(capsys, HF.BotCheck("bot check"), monkeypatch=monkeypatch)
    assert rc == 1 and len(calls) == 1
    assert any(P.STOPS["challenge"].split(";")[0] in ln for ln in out)


def test_a_stop_on_the_other_report_ends_the_probe(monkeypatch, capsys):
    rc, out, calls = run(capsys, ok(report_page(alias=True)), Resp(b"", status=202, url=OTHER_FINAL),
                         monkeypatch=monkeypatch)
    assert rc == 1 and len(calls) == 2
    assert any(ln.startswith("other report: HTTP 202: stopped") for ln in out)


def test_the_page_probe_still_takes_no_other_argument(capsys):
    assert P.main(["columns", "x"]) == 2
    assert capsys.readouterr().out == "tn-page-probe: takes no arguments but columns\n"


# ---------------------------------------------------------------- redirects, settings, values and tokens

def test_a_redirect_away_from_the_report_page_is_not_followed(monkeypatch, capsys):
    away = Resp(b"", status=302, headers={"Location": "https://example.org/unrelated"}, url=R.page_url("window"))
    rc, out, calls = run(capsys, away, monkeypatch=monkeypatch)
    assert rc == 1 and len(calls) == 1 and all(c["allow_redirects"] is False for c in calls)
    assert any(P.STOPS_COLUMNS["redirect"].split(";")[0] in ln for ln in out)


SESSION_AT = R.page_url("window").replace("p=2005:34250::", "p=2005:34250:5000000000003:")


def test_the_hosts_one_redirect_into_a_new_session_is_followed_within_the_first_page(monkeypatch, capsys):
    # the reader's own account of the report page (its step 1): the host opens a session and redirects to the page in
    # it, the same address with the session number added; that one hop is part of the first page
    hop = Resp(b"", status=302, headers={"Location": SESSION_AT}, url=R.page_url("window"))
    rc, out, calls = run(capsys, hop, ok(report_page(reports=(("Default", "1. Primary Report", True),)), SESSION_AT),
                         monkeypatch=monkeypatch)
    assert rc == 0 and len(calls) == 2 and calls[1]["url"] == SESSION_AT
    assert out[-1].startswith("done: pages asked 1;")


@pytest.mark.parametrize("location", [
    SESSION_AT.replace("::NO:RIR", ":CSV::RIR"),                      # another request (the CSV)
    SESSION_AT.replace("RIR", "CIR"),                                  # other items
    "https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34250:5000000000003",
    SESSION_AT + "&p_instance=1",
    "https://example.org/dataviewers/f?p=2005:34250:5000000000003::NO:RIR",
])
def test_any_other_redirect_stops_the_probe_unfollowed(monkeypatch, capsys, location):
    hop = Resp(b"", status=302, headers={"Location": location}, url=R.page_url("window"))
    rc, out, calls = run(capsys, hop, monkeypatch=monkeypatch)
    assert rc == 1 and len(calls) == 1
    assert any(P.STOPS_COLUMNS["redirect"].split(";")[0] in ln for ln in out)


def test_a_second_redirect_is_not_followed(monkeypatch, capsys):
    hop = Resp(b"", status=302, headers={"Location": SESSION_AT}, url=R.page_url("window"))
    again = Resp(b"", status=302, headers={"Location": SESSION_AT}, url=SESSION_AT)
    rc, out, calls = run(capsys, hop, again, monkeypatch=monkeypatch)
    assert rc == 1 and len(calls) == 2


def test_the_second_page_never_follows_a_redirect(monkeypatch, capsys):
    away = Resp(b"", status=302, headers={"Location": "https://example.org/unrelated"}, url=OTHER_FINAL)
    rc, out, calls = run(capsys, ok(report_page(alias=True)), away, monkeypatch=monkeypatch)
    assert rc == 1 and len(calls) == 2
    assert any(ln.startswith("other report: HTTP 302: stopped") for ln in out)


@pytest.mark.parametrize("href", [
    "f?p=2005:34250:5000000000003:IR_REPORT_EXAMPLE_ALT&p_instance=12345",
    "f?p=2005:34250:5000000000003:IR_REPORT_EXAMPLE_ALT&ajaxIdentifier=OPAQUETOKEN",
    "f?p=2005:34250:9999999999999:IR_REPORT_EXAMPLE_ALT",
    "wwv_flow.ajax?p=2005:34250::IR_REPORT_EXAMPLE_ALT",
    "f?p=2005:34251::IR_REPORT_EXAMPLE_ALT&p=2005:34250::IR_REPORT_EXAMPLE_ALT",
    "https://example.org/dataviewers/f?p=2005:34250::IR_REPORT_EXAMPLE_ALT",
    "f?p=2005:34250:5000000000003:IR_REPORT_EXAMPLE_ALT:NO:1:P1_X:Y",
])
def test_a_link_outside_the_documented_form_or_the_readers_session_is_not_asked(monkeypatch, capsys, href):
    link = f'<a href="{href}">Example Alt Report</a>'
    rc, out, calls = run(capsys, ok(report_page(alias=link)), monkeypatch=monkeypatch)
    assert rc == 0 and len(calls) == 1
    assert any("not asked" in ln for ln in out)


def test_a_link_to_the_default_report_or_one_not_named_in_the_selector_is_not_asked(monkeypatch, capsys):
    # one report, no option marked: HTML shows the first, so it is the default and nothing else is listed
    only = (("Default", "1. Primary Report", False),)
    link = '<a href="f?p=2005:34250:5000000000003:IR_REPORT_PRIMARY">Primary Report</a>'
    rc, out, calls = run(capsys, ok(report_page(alias=link, reports=only)), monkeypatch=monkeypatch)
    assert len(calls) == 1 and "  report: Primary Report (group: Default) (the one shown)" in out
    # another report is listed, but the link names a report that is not it
    link = '<a href="f?p=2005:34250:5000000000003:IR_REPORT_OTHER">Some Other Name</a>'
    rc, out, calls = run(capsys, ok(report_page(alias=link)), monkeypatch=monkeypatch)
    assert len(calls) == 1


def test_a_header_or_label_that_repeats_a_value_or_a_token_is_withheld(monkeypatch, capsys):
    page = report_page(headers=("Site", "Confidential Person"),
                       settings='{"ajaxIdentifier": "SECRETTOKENVALUE", "columns": [{"label": "SECRETTOKENVALUE"}, '
                                '{"label": "Example Hidden Field"}]}')
    page = page.replace("<table>", "<dl><dd>Confidential Person</dd></dl><table>")
    rc, out, _ = run(capsys, ok(page), monkeypatch=monkeypatch)
    text = "\n".join(out)
    assert "Confidential Person" not in text and "SECRETTOKENVALUE" not in text
    assert "  listed column: Example Hidden Field" in out
    assert out.count("  listed column: [withheld: holds a value the page shows]") == 1


def test_settings_in_a_comment_or_a_string_are_not_the_reports_settings(monkeypatch, capsys):
    page = report_page().replace(
        "</body>", '<script>/* x.interactiveReport({"columns":[{"label":"Private Script Text"}]}) */'
                   'var s = "interactiveReport({\\"columns\\":[{\\"label\\":\\"Other Private Text\\"}]})";'
                   '// y.interactiveReport({"columns":[{"label":"Third Private Text"}]})\n</script></body>')
    rc, out, _ = run(capsys, ok(page), monkeypatch=monkeypatch)
    text = "\n".join(out)
    assert "Private Script Text" not in text and "Third Private Text" not in text
    assert "report page: a list of the report's columns beyond the visible ones: not determinable (no report settings read)" in out


def test_the_chooser_entry_in_the_markup_is_present(monkeypatch, capsys):
    page = report_page().replace("<table>", '<div id="R1_select_columns"></div><table>')
    rc, out, _ = run(capsys, ok(page), monkeypatch=monkeypatch)
    assert "report page: column chooser entry: present" in out


def test_a_label_keeps_its_letters(monkeypatch, capsys):
    rc, out, _ = run(capsys, ok(report_page(settings='{"columns": [{"label": "Qu\\u00e9bec Field"}, {"label": "Québec"}]}')),
                     monkeypatch=monkeypatch)
    assert "  listed column: Québec Field" in out and "  listed column: Québec" in out


@pytest.mark.parametrize("script", [
    "var s = 'interactiveReport({\"columns\":[{\"label\":\"Private Script Text\"}]})';",
    "var s = `interactiveReport({\"columns\":[{\"label\":\"Private Script Text\"}]})`;",
])
def test_a_call_inside_a_string_is_not_the_reports_settings(monkeypatch, capsys, script):
    page = report_page().replace("</body>", f"<script>{script}</script></body>")
    rc, out, _ = run(capsys, ok(page), monkeypatch=monkeypatch)
    assert "Private Script Text" not in "\n".join(out)


def test_display_only_items_and_options_without_end_tags_are_values(monkeypatch, capsys):
    page = report_page(headers=("Site", "Private Person", "Other Person")).replace(
        "<table>", '<span id="P34250_OWNER_DISPLAY" class="apex-item-display-only">Private Person</span>'
                   "<select><option>Other Person<option>Third</select><table>")
    rc, out, _ = run(capsys, ok(page), monkeypatch=monkeypatch)
    text = "\n".join(out)
    assert "Private Person" not in text and "Other Person" not in text and "  column: Site" in out


def test_a_token_in_any_script_is_withheld_where_a_label_repeats_it(monkeypatch, capsys):
    page = report_page(headers=("Site", "SECRETTOKENVALUE"))           # the fixture's script carries the token
    rc, out, _ = run(capsys, ok(page), monkeypatch=monkeypatch)
    assert "SECRETTOKENVALUE" not in "\n".join(out)
    # a listed label written once, as the label it is, is printed; a token that is also a label is withheld
    page = report_page(settings='{"ajaxIdentifier": "SECRETTOKENVALUE", "columns": [{"label": "SECRETTOKENVALUE"}, '
                                '{"label": "Example Hidden Field"}]}')
    rc, out, _ = run(capsys, ok(page), monkeypatch=monkeypatch)
    assert "SECRETTOKENVALUE" not in "\n".join(out) and "  listed column: Example Hidden Field" in out


def test_a_download_format_passes_shown(monkeypatch, capsys):
    page = report_page(settings='{"downloadFormats": ["CSV", "PDF"]}').replace("<table>", '<input value="CSV"><table>')
    rc, out, _ = run(capsys, ok(page), monkeypatch=monkeypatch)
    assert "report page: download formats named: [withheld: holds a value the page shows], PDF" in out


@pytest.mark.parametrize("cell", [
    '<th class="a-IRR-header a-IRR-header--group" colspan="5" id="b1">Status : Example Unique Break Value</th>',
    '<th class="a-IRR-header" colspan="5" id="b1">Status : Example Unique Break Value</th>',
    '<th class="a-IRR-header a-IRR-header--group" id="b1">Status : Example Unique Break Value</th>',
])
def test_a_control_break_row_is_withheld_and_counted(monkeypatch, capsys, cell):
    # the break column leaves the cells, so its value is in no td: the group header row is never printed
    page = report_page().replace("<tbody>", f"<tbody><tr>{cell}</tr>")
    rc, out, _ = run(capsys, ok(page), monkeypatch=monkeypatch)
    text = "\n".join(out)
    assert "Example Unique Break Value" not in text and "Status :" not in text
    assert "report page: 1 group header rows, withheld" in out
    assert "report page: 5 visible column headers" in out
