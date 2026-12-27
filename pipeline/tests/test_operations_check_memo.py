"""The record check once a process (operations/base.py, module docstring, "The record check once a process"): a state
file whose exact bytes were record-checked earlier in the process is not record-checked again; every check across the
files runs on every load, and a commit swaps in only files whose bytes read back were checked. Synthetic sources only:
invented ids, names and points.
Run from pipeline/: python -m pytest tests/test_operations_check_memo.py -q
"""
from __future__ import annotations

import copy
import os
import time
import types
from pathlib import Path

import pytest

from operations import base, record_schema, schema

STATE = "MO"
W, S, E, N = schema.STATE_BOX[STATE]
AT = "2026-12-22T07:41:00Z"
ONE, TWO = "zz-memo-one", "zz-memo-two"


def record(sid: str, i: int, read_at: str = AT) -> dict:
    """An invented operation shaped like a permit list's (about a kilobyte as saved)."""
    key = f"ZZ{i:07d}"
    return schema.operation(
        sid, key, STATE, name_as_written=f"Example Ridge Farm {i}", county_as_written="Example",
        lat=round(S + (N - S) * (i % 97 + 1) / 99, 6), lon=round(W + (E - W) * (i % 89 + 1) / 91, 6),
        point_basis="feature", point_words="Outfall",
        point_method_as_written="Place Coordinates Were Established: Outfall Pipe; Method Used to Determine "
                                "Coordinates: GPS",
        animals_as_written=[{"label": "Total number of animals", "kind": "Swine over 55 pounds", "count": 1000 + i}],
        animal_units_as_written=400 + i,
        permits=[{"number": key, "kind_as_written": "Site Specific", "type_as_written": "Site-Specific CAFO",
                  "status_as_written": "Issued"}],
        status_as_written="Issued",
        dates_as_written={"Date permit issued": "2017-05-15", "Date permit expires": "2027-12-31"},
        receiving_water_as_written="Tributary to Example Creek", link_ids={"permit": key},
        read_at=read_at, norm={"family": "swine", "status": "in_force", "class_as_listed": "Class IA"})


def read_doc(sid: str, n: int, read_at: str = AT) -> dict:
    return {"source_id": sid, "read_at": read_at, "count": n, "stated_count": n, "rows_read": n,
            "source_updated": None, "version": 1, "dropped": {}, "notes": {},
            "operations": [record(sid, i, read_at) for i in range(n)]}


def act(sid: str, i: int) -> dict:
    """An invented inspection record of a record reader."""
    return {"record_id": f"{sid}:INS{i:05d}", "source_id": sid, "state": "IA", "number": f"IAG01{i:04d}",
            "kind": "inspection", "retrieved_at": AT}


def records_doc(sid: str, n: int) -> dict:
    return {"source_id": sid, "read_at": AT, "count": n, "stated_count": n, "rows_read": n, "source_updated": None,
            "version": 1, "dropped": {}, "notes": {}, "withheld": [], "source_times": {}, "archives": {},
            "records": [act(sid, i) for i in range(n)]}


def write_state(state: Path, docs: dict) -> None:
    """The files as an earlier process left them, written by base._write (the bytes a commit writes) and checked
    by nothing here, so this process has record-checked none of them."""
    index = {}
    for name, doc in docs.items():
        base._write(state / name, doc)
        index[doc["source_id"]] = {"source_id": doc["source_id"], "state": STATE, "read_at": doc["read_at"],
                                   "probed_at": None, "last_good": {k: doc[k] for k in base.SUMMARY_KEYS},
                                   "held": None, "failure": None,
                                   "last_run": {"at": doc["read_at"], "outcome": "accepted"}}
    base._write(state / "index.json", dict(sorted(index.items())))


def two_sources(state: Path) -> None:
    write_state(state, {f"{ONE}.json": read_doc(ONE, 30), f"{TWO}.json": read_doc(TWO, 20)})


def one_byte(path: Path, old: bytes, new: bytes) -> None:
    """One byte changed at the first place old is found; the file keeps its size and its modification time."""
    assert len(old) == len(new) and sum(a != b for a, b in zip(old, new)) == 1
    data, st = path.read_bytes(), path.stat()
    i = data.index(old)
    path.write_bytes(data[:i] + new + data[i + len(old):])
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))


class Count:
    def __init__(self, real):
        self.real, self.n = real, 0

    def __call__(self, *a, **kw):
        self.n += 1
        return self.real(*a, **kw)


@pytest.fixture
def checks(monkeypatch):
    """Calls of the per-record check of a list's saved read (schema.check_operation, as base calls it)."""
    c = Count(schema.check_operation)
    monkeypatch.setattr(base, "check_operation", c)
    return c


@pytest.fixture
def record_checks(monkeypatch):
    """Calls of the record readers' per-file record check (record_schema.check_records)."""
    c = Count(record_schema.check_records)
    monkeypatch.setattr(record_schema, "check_records", c)
    return c


# ------------------------------------------------------------------ a: a hit skips the per-record check

def test_a_second_load_of_the_same_bytes_skips_the_per_record_check(tmp_path, checks):
    state = tmp_path / "ops"
    two_sources(state)
    first = base.load_generation(state)
    assert checks.n == 50                               # every record of both files, once
    checks.n = 0
    second = base.load_generation(state)
    assert checks.n == 0                                # the same bytes: no record is checked again
    assert second == first                              # and the load returns the same index and documents


# ------------------------------------------------------------------ b: one changed byte is checked again

def test_one_changed_byte_in_a_file_of_the_same_name_is_checked_again_and_a_broken_record_refused(tmp_path, checks):
    state = tmp_path / "ops"
    two_sources(state)
    base.load_generation(state)
    # the same name, size and modification time; one byte of a name changed
    one_byte(state / f"{ONE}.json", b'Example Ridge Farm 3"', b'Example Bidge Farm 3"')
    checks.n = 0
    _index, docs = base.load_generation(state)
    assert checks.n == 30                               # that file again, every record of it; the other one not
    assert docs[f"{ONE}.json"]["operations"][3]["name_as_written"] == "Example Bidge Farm 3"
    # one byte that breaks a record (a state with no box): refused on every load, as a failed check is never
    # remembered
    one_byte(state / f"{ONE}.json", b'"state":"MO"', b'"state":"MX"')
    for _ in range(2):
        checks.n = 0
        with pytest.raises(base.StateError) as e:
            base.load_generation(state)
        assert e.value.kind == "state_unreadable" and checks.n >= 1


# ------------------------------------------------------------------ c: a set-aside result is remembered

def test_a_set_aside_result_is_remembered_with_the_same_set_aside_and_index_entry(tmp_path, checks):
    state = tmp_path / "ops"
    one = read_doc(ONE, 30)
    one["operations"][0]["name_as_written"] = "Example Farm owner@example.org"     # kept under an older check
    write_state(state, {f"{ONE}.json": one, f"{TWO}.json": read_doc(TWO, 20)})
    aside = {}
    index, docs = base.load_generation(state, aside)
    assert checks.n == 50 and aside == {ONE: 30}
    assert index[ONE]["set_aside"] == {"count": 30} and index[ONE]["last_good"] is None
    assert set(docs) == {f"{TWO}.json"}
    checks.n = 0
    again = {}
    assert base.load_generation(state, again) == (index, docs)
    assert checks.n == 0 and again == aside             # the same set-aside and index entry, no record checked
    with pytest.raises(base.StateError) as e:           # without set_aside such a state is refused, as before
        base.load_generation(state)
    assert e.value.kind == "state_unreadable" and checks.n == 0


# ------------------------------------------------------------------ d: a run over 38 sources of realistic size

SOURCES = 38
SIZE = 474          # records a file: the median of the 38 read files of the lists state (2026-12-27: 474 records)
CAP_S = 90.0        # seconds: the reason is in the test's docstring


def stand_in(sid: str, doc: dict) -> types.ModuleType:
    """A reader that reads its source whole every run and finds the same records (accepted, a new read time)."""
    m = types.ModuleType(f"stand_in_{sid.replace('-', '_')}")
    m.SOURCE_ID, m.STATE, m.VERSION = sid, STATE, 1
    m.probe = lambda ctx: {}
    m.read = lambda ctx, probed: base.ReadResult(records=copy.deepcopy(doc["operations"]), stated_count=doc["count"],
                                                 rows_read=doc["count"])
    return m


def test_a_run_over_38_sources_of_realistic_size_stays_under_its_time_cap(tmp_path):
    """One run as the weekly job makes it: 38 sources, each read whole and accepted, so each commit changes one file.
    Each source's load and commit used to record-check every file of the state again (38 x 474 records twice a
    source); with the memo the first load checks every file once, and each later load and read-back checks only the
    file that changed. Measured where the test was written (2026-12-27, other work running beside it): 366 s without
    the memo, 27 s with it, of which about 13 s are the 54,036 record checks the memo cannot skip, three a record
    (the first load, and each source's new read at its read and at its read-back). CAP_S, 90 s, is more than three
    times the time with the memo, for a machine twice as slow, and a quarter of the time without it."""
    state = tmp_path / "ops"
    sids = [f"zz-memo-source-{i:02d}" for i in range(SOURCES)]
    docs = {f"{sid}.json": read_doc(sid, SIZE) for sid in sids}
    write_state(state, docs)
    t = time.perf_counter()
    for k, sid in enumerate(sids):
        ctx = base.Context(source_id=sid, read_at=f"2026-12-29T07:41:{k:02d}Z", meter=base.Meter(),
                           sleep=lambda s: None)
        e = base.run_source(stand_in(sid, docs[f"{sid}.json"]), ctx, state)
        assert e["failure"] is None and e["last_run"]["outcome"] == "accepted" and e["saved"]
    took = time.perf_counter() - t
    assert took < CAP_S, f"the run over {SOURCES} sources took {took:.1f} s (cap {CAP_S:.0f} s)"
    index, got = base.load_generation(state)
    assert set(index) == set(sids) and all(index[s]["last_good"]["read_at"].startswith("2026-12-29") for s in sids)
    assert all(got[n]["count"] == SIZE for n in docs)


# ------------------------------------------------------------------ e: bytes changed between write and read-back

def test_bytes_that_change_between_the_write_and_the_read_back_are_checked_again(tmp_path, checks, monkeypatch):
    state = tmp_path / "ops"
    two_sources(state)
    index, docs = base.load_generation(state)           # both files checked, their bytes remembered
    real = base._write
    change = {}

    def write(path, obj):
        real(path, obj)
        if path.name == f"{ONE}.json" and change:
            one_byte(path, *change["bytes"])             # the bytes on disk are not the ones the documents give

    monkeypatch.setattr(base, "_write", write)
    # a change that keeps every rule: that file is checked again from the bytes read back, the other is not, and the
    # generation is swapped in with the bytes that were checked
    change["bytes"] = (b'Example Ridge Farm 3"', b'Example Bidge Farm 3"')
    checks.n = 0
    base.commit_generation(state, copy.deepcopy(index), copy.deepcopy(docs))
    assert checks.n == 30
    assert b"Example Bidge Farm 3" in (state / f"{ONE}.json").read_bytes()
    # a change that breaks a record: refused at the read-back, nothing swapped in, the old generation whole
    before = {p.name: p.read_bytes() for p in state.iterdir()}
    change["bytes"] = (b'"state":"MO"', b'"state":"MX"')
    checks.n = 0
    with pytest.raises(base.StateError) as e:
        base.commit_generation(state, copy.deepcopy(index), copy.deepcopy(docs))
    assert e.value.kind == "state_write" and checks.n >= 1
    assert {p.name: p.read_bytes() for p in state.iterdir()} == before
    assert not state.with_name("ops.next").exists() and not state.with_name("ops.old").exists()
    monkeypatch.setattr(base, "_write", real)
    # documents made in memory and never read from disk are checked from the bytes read back, not trusted as written
    bad = copy.deepcopy(docs)
    bad[f"{TWO}.json"]["operations"][0]["state"] = "MX"
    with pytest.raises(base.StateError) as e:
        base.commit_generation(state, copy.deepcopy(index), bad)
    assert e.value.kind == "state_write"
    assert {p.name: p.read_bytes() for p in state.iterdir()} == before
    assert set(base.load_generation(state)[1]) == set(docs)


# ------------------------------------------------------------------ f: the in-place rules on a hit

def test_the_rules_that_change_records_in_place_apply_on_a_hit_as_on_a_miss(tmp_path, checks):
    state = tmp_path / "ops"
    one = read_doc(ONE, 30)
    po, out, inside = one["operations"][:3]
    po.update(address_as_written="P.O. Box 12", address_basis="location", town_as_written="TBD")
    out.update(lat=N + 0.5, lon=W + 0.5)                # outside today's box, saved without the mark
    out.pop("point_outside_box", None)
    inside["point_outside_box"] = True                  # inside today's box, saved with the mark
    write_state(state, {f"{ONE}.json": one, f"{TWO}.json": read_doc(TWO, 20)})
    loads = []
    for _ in range(2):
        checks.n = 0
        index, docs = base.load_generation(state)
        loads.append((checks.n, index, docs))
    assert [n for n, _i, _d in loads] == [50, 0]        # the second load is a hit
    for _n, _index, docs in loads:
        po, out, inside = docs[f"{ONE}.json"]["operations"][:3]
        assert po["address_as_written"] is None and po["address_basis"] is None and po["town_as_written"] is None
        assert out["point_outside_box"] is True and "point_outside_box" not in inside
    assert loads[0][1:] == loads[1][1:]                 # the hit returns what the full check returned
    saved = (state / f"{ONE}.json").read_bytes()        # the file itself keeps what the memo's bytes hold
    assert b"P.O. Box 12" in saved and b'"town_as_written":"TBD"' in saved



# ------------------------------------------------------------------ f2: the outside-the-box mark by the present box

def test_a_hit_marks_a_point_by_the_box_of_the_present_load(tmp_path, checks, monkeypatch):
    """A point outside the box loads with its mark; the box then takes it in (a box made wider within the process):
    the same bytes load as a hit, and the mark follows the present box as a full check's would."""
    state = tmp_path / "ops"
    doc = read_doc(ONE, 3)
    rec = doc["operations"][0]
    rec["lat"] = round(N + 0.4, 6)                      # north of the box
    schema.mark_outside_box(rec)
    assert rec["point_outside_box"] is True
    write_state(state, {f"{ONE}.json": doc})
    _index, docs = base.load_generation(state)
    assert docs[f"{ONE}.json"]["operations"][0]["point_outside_box"] is True
    checks.n = 0
    monkeypatch.setitem(schema.STATE_BOX, STATE, (W, S, E, N + 1.0))
    _index, hit = base.load_generation(state)
    assert checks.n == 0                                # still a hit
    got = hit[f"{ONE}.json"]["operations"][0]
    assert "point_outside_box" not in got               # the present box takes the point in
    schema.check_operation(got)                         # the record passes the check a miss runs on it
    base.clear_checked()
    _index, full = base.load_generation(state)
    assert full == hit                                  # what a full check returns

# ------------------------------------------------------------------ g: the records state the same way

def test_the_records_state_skips_check_records_on_a_hit_and_checks_a_changed_byte_again(tmp_path, record_checks):
    state = tmp_path / "records"
    a, b = sorted(base.RECORD_SOURCES)[:2]
    write_state(state, {f"{a}.json": records_doc(a, 12), f"{b}.json": records_doc(b, 8)})
    first = base.load_generation(state)
    assert record_checks.n == 2                         # once a file
    record_checks.n = 0
    assert base.load_generation(state) == first and record_checks.n == 0
    one_byte(state / f"{a}.json", b'"number":"IAG010003"', b'"number":"IAG020003"')
    _index, docs = base.load_generation(state)
    assert record_checks.n == 1 and docs[f"{a}.json"]["records"][3]["number"] == "IAG020003"
    # a changed byte that puts a record out of its shape: checked again, and that source alone is set aside
    one_byte(state / f"{a}.json", b'"kind":"inspection"', b'"kind":"inspectioX"')
    for n in (1, 0):                                    # the second load of those bytes is a hit
        record_checks.n = 0
        aside = {}
        index, docs = base.load_generation(state, aside)
        assert record_checks.n == n and aside == {a: 12}
        assert index[a]["set_aside"] == {"count": 12} and set(docs) == {f"{b}.json"}


# ------------------------------------------------------------------ h: every test starts with the memo empty

@pytest.mark.parametrize("turn", [1, 2])
def test_every_test_starts_with_the_memo_empty(tmp_path, turn):
    assert base._CHECKED == {}
    state = tmp_path / "ops"
    write_state(state, {f"{ONE}.json": read_doc(ONE, 3)})
    base.load_generation(state)
    assert len(base._CHECKED) == 1                      # left filled, for the next test to find emptied
