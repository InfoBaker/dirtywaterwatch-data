"""The public words of every reader's left-out counts (ingest/left_out_words.py).

The Sources page prints each key of a feed's meta.left_out and meta.listed_without_status after "N records about":
every reader's LeftOutLabels table is read here, found by importing each module of the ingest package that names
LeftOutLabels (a few modules are scripts that read their arguments when imported), so a new reader's table is read
without a change to this file."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest.left_out_words import LeftOutLabels, label_fault, public_counts  # noqa: E402


INGEST = Path(__file__).resolve().parents[1] / "ingest"


def _tables() -> list[tuple[str, LeftOutLabels]]:
    for src in sorted(INGEST.rglob("*.py")):
        if src.name == "left_out_words.py" or "LeftOutLabels" not in src.read_text(encoding="utf-8"):
            continue
        importlib.import_module(".".join(("ingest", *src.relative_to(INGEST).with_suffix("").parts)))
    return list(LeftOutLabels.tables)


def test_every_reader_left_out_label_is_public_wording():
    tables = _tables()
    modules = {name for name, _ in tables}
    # the readers whose counts reach the Sources page through a table (a floor: a new reader adds to it)
    assert {"ingest.ct_deep_spills_farm", "ingest.tx_tceq_spills_farm", "ingest.tx_tceq_complaints_livestock",
            "ingest.mn_mpca_incidents", "ingest.mi_egle_peas_farm", "ingest.md_mde_fish_kills",
            "ingest.ar_deq_complaints_livestock", "ingest.ar_deq_complaints_livestock_legacy"} <= modules
    faults = [f"{name}: {code!r}: {label_fault(label)}" for name, t in tables for code, label in t.items()
              if label_fault(label)]
    assert not faults, faults


@pytest.mark.parametrize("label", ["not_livestock_waste", "count", "Count", "", "  ", None, " odor"])
def test_label_fault_catches_codes(label):
    assert label_fault(label)


@pytest.mark.parametrize("label", ["no livestock waste named", "an odor, flies or dust", "a fish farm (aquaculture)"])
def test_label_fault_passes_phrases(label):
    assert label_fault(label) is None


def test_public_counts_keeps_every_count_and_the_bookkeeping():
    labels = {"count": "an incident dated before 2000", "air_release_only": "an air incident"}
    got = public_counts({"before": "2000-01-01", "by_year": {"1999": 3}, "count": 3, "air_release_only": 0}, labels)
    assert got == {"before": "2000-01-01", "by_year": {"1999": 3}, "an incident dated before 2000": 3,
                   "an air incident": 0}
    assert public_counts(None, labels) is None
    with pytest.raises(ValueError):
        public_counts({"new_reason": 1}, labels)
