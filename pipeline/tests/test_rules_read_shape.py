"""The `read` strings of beach_reason in data/rules.json are printed inside a sentence ("We read {read}."), so each is
a noun phrase that opens in lower case and carries no full stop of its own. Run from pipeline/:
python -m pytest tests/test_rules_read_shape.py -q
"""
from __future__ import annotations

import json
from pathlib import Path

RULES = json.loads((Path(__file__).resolve().parents[2] / "data" / "rules.json").read_text(encoding="utf-8"))


def reads():
    return {sid: src["read"] for sid, src in RULES["beach_reason"]["sources"].items() if src.get("read")}


def test_there_are_read_strings_to_check():
    assert len(reads()) >= 20


def test_a_read_string_fits_the_sentence_it_is_printed_in():
    for sid, read in reads().items():
        assert read == read.strip(), sid
        assert not read.endswith((".", ",", ";", ":")), (sid, read[-30:])
        assert not read.startswith(("The ", "A ", "An ", "Its ", "Each ")), (sid, read[:30])
        assert ". " not in read.replace("E. coli", "E coli"), (sid, "more than one sentence")


def test_the_california_county_readers_and_the_park_notice_read_as_one_phrase():
    r = reads()
    assert r["ca-ventura-beach"] == ("the county posting reason, reported bacteria indicators or published advisory "
                                     "definition (a status with no stated water-quality reason is listed only)")
    assert r["pa-dcnr-swimming"].startswith("the park notice's stated reason")
