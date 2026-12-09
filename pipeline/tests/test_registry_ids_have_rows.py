"""Every registry id an ingester writes has a registry row (2026-12-09).

An events file's meta may name the registry rows its feed reads ("registry_ids"); status.registry_rows looks each one up
in data/sources and skips, without a word, an id with no row. Four ingesters named such ids: dc_water_sso
("dc-dcwater-sso-csv"), ms_jxn_sewer_quarterly ("ms-jxn-water"), sc_des_overflows ("sc-des-sso-database") and
wy_deq_spills ("wy-deq-spills-portal"); their feed rows listed the same ids. Each is a research row with status "used"
and role "events" (research/<st>/sources.json) that scripts/registry_rows_from_research.py writes a row for, and none
had been written. They now have rows, made by that script's render() and named as the feed row that reads them (one
source, one name), so /sources/ lists them and the export carries them among the feed's registry_ids.

The ids are read from the code (ast), not from events files (data/build is not in git). The scan reads every
`"registry_ids": v` key, `registry_ids=v` argument (dict(), update(), a helper), `x["registry_ids"] = v` and
`x.setdefault("registry_ids", v)`, where v is literals, constants (the module's or another ingest module's),
list()/tuple()/sorted() of them, or D["registry_ids"] of a module-level dict D; and a dict that unpacks a module-level
dict naming ids ({**SHARED_META}, by its own name, an imported name or module.NAME) counts those ids for the module
that unpacks it. A few modules write the feed's own id, known only at run time (a shared reader called per feed, the
generic runner's row); DYNAMIC lists them, and the feed ids those modules and their callers name must each have a row
of their own.

What the scan cannot follow (ids read from a file or the previous run's meta, built from a computed key, or handed in
by a caller as a variable) the status build sees as it reads them: status.registry_ids_without_rows counts every id a
feed names (its meta, its row's registry_ids, the alias table) that has no row, logs them by feed and records them in
status.json ("registry_ids_without_row", and the count in "counts"), without failing the run.

Its first runs (refresh 48310918688, 2026-12-09) named three ids three feed rows list in registry_ids:
fed-beacon-beach-actions -> fed-beacon2-beach-actions-reports, oh-operator-sso-reports -> oh-sso-annual-reports and
wi-dnr-beach-health -> wi-wdnr-beach-health. Each is the research row of the product its feed reads (research/<area>/
sources.json, status "used", a data role), so each reference is right and the row was missing: the script's render()
writes it, with the feed row's homepage (registry_rows_from_research.HOMEPAGES), the states BEACON's research lists one
by one, and a name: the feed row's where the research row is the same product, a name of its own where it is a part
(Ohio's annual reports, beside the consent-decree tables the feed also reads). Now the guard finds no id without a row
on every feed row and alias, and on every id the scan finds an ingester writing (test below).
"""
from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import status as S  # noqa: E402
from export import build as X  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
INGEST = ROOT / "pipeline" / "ingest"

# module -> how the registry id it writes is chosen at run time (always the feed's own id)
DYNAMIC = {
    "ar_deq_hab_advisories": "the generic runner's row: the feed row's own registry_ids",
    "ar_deq_overflow_incidents": "the generic runner's row: the feed row's own registry_ids",
    "ca_county_beach_common": "module.SOURCE_ID of each county reader that calls it",
    "ca_swrcb_private_laterals": "its SOURCE_ID for the current or the historical file",
    "in_echo_cso_monthly": "the source id it is called with (Indiana's, and echo_dmr_cso_states' per state)",
    "notice_set": "the source id each notice reader passes",
    "oh_city_cso_common": "the source id each Ohio city reader passes",
    "oh_cso_pdf_notices": "the source id each Ohio PDF-notice reader passes",
    "tx_utility_spill_news": "the source_id of each utility in its table",
}

# research area, row id, the feed row that reads it, the module and the constant that names it
ADDED = [
    ("dc", "dc-dcwater-sso-csv", "dc-water-sso", "dc_water_sso", "REGISTRY_ID"),
    ("ms", "ms-jxn-water", "ms-jxn-sewer-quarterly", "ms_jxn_sewer_quarterly", "REGISTRY_ID"),
    ("sc", "sc-des-sso-database", "sc-des-overflow-list", "sc_des_overflows", "REGISTRY_IDS"),
    ("wy", "wy-deq-spills-portal", "wy-deq-spill-list", "wy_deq_spills", "REGISTRY_IDS"),
]

# research area, row id, the feed row whose registry_ids name it, the row's name (None: the feed row's, one product)
FEED_ROW_ADDED = [
    ("federal", "fed-beacon2-beach-actions-reports", "fed-beacon-beach-actions", None),
    ("oh", "oh-sso-annual-reports", "oh-operator-sso-reports",
     "Ohio sewer operators' annual sanitary sewer overflow reports"),
    ("wi", "wi-wdnr-beach-health", "wi-dnr-beach-health", None),
]


def _constants(tree: ast.Module) -> dict[str, list[str]]:
    """Module-level NAME = "id" and NAME = ["id", ...]."""
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            v = node.value
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                out[node.targets[0].id] = [v.value]
            elif isinstance(v, (ast.List, ast.Tuple)) and all(isinstance(e, ast.Constant) and isinstance(e.value, str)
                                                              for e in v.elts):
                out[node.targets[0].id] = [e.value for e in v.elts]
    return out


KEY = "registry_ids"


def _given(node: ast.AST) -> list[ast.AST]:
    """The expressions a node gives as registry ids: a {"registry_ids": v} key, a registry_ids=v argument (dict(),
    update(), a helper), x["registry_ids"] = v and x.setdefault("registry_ids", v)."""
    if isinstance(node, ast.Dict):
        return [v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and k.value == KEY]
    if isinstance(node, ast.Call):
        out = [k.value for k in node.keywords if k.arg == KEY]
        if isinstance(node.func, ast.Attribute) and node.func.attr == "setdefault" and len(node.args) == 2 \
                and isinstance(node.args[0], ast.Constant) and node.args[0].value == KEY:
            out.append(node.args[1])
        return out
    if isinstance(node, ast.Assign):
        return [node.value for t in node.targets
                if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value == KEY]
    return []


class _Module:
    """An ingest module's names: string constants, module-level dicts that name registry ids, and what it imports
    from other ingest modules (a name, or the module itself)."""

    def __init__(self, path: Path, stems: set[str]):
        self.stem, self.tree = path.stem, ast.parse(path.read_text())
        self.consts = _constants(self.tree)
        self.dicts: dict[str, list[str] | None] = {}
        self.imported: dict[str, tuple[str, str]] = {}      # local name -> (module, its name there)
        self.modules: dict[str, str] = {}                   # local alias -> module
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom):
                src = node.module or ""
                if node.level == 0 and src == "ingest" or node.level > 0 and not src:
                    self.modules.update({a.asname or a.name: a.name for a in node.names if a.name in stems})
                elif (src.removeprefix("ingest.") if node.level == 0 else src) in stems:
                    src = src.removeprefix("ingest.")
                    self.imported.update({a.asname or a.name: (src, a.name) for a in node.names})
            elif isinstance(node, ast.Import):              # import x, import ingest.x as y
                self.modules.update({a.asname or a.name: a.name.removeprefix("ingest.") for a in node.names
                                     if a.name.removeprefix("ingest.") in stems and (a.asname or "." not in a.name)})


def _lookup(e: ast.AST, mod: _Module, mods: dict, table: str) -> tuple[bool, list[str] | None]:
    """(found, ids) for a name or module.name in one of the modules' tables ("consts" or "dicts")."""
    if isinstance(e, ast.Name):
        if e.id in getattr(mod, table):
            return True, getattr(mod, table)[e.id]
        if e.id in mod.imported:
            there, name = mod.imported[e.id]
            if name in getattr(mods[there], table):
                return True, getattr(mods[there], table)[name]
    if isinstance(e, ast.Attribute) and isinstance(e.value, ast.Name) and e.value.id in mod.modules:
        there = getattr(mods[mod.modules[e.value.id]], table)
        if e.attr in there:
            return True, there[e.attr]
    return False, None


def _ids(v: ast.AST, mod: _Module, mods: dict) -> list[str] | None:
    """The ids a registry_ids value names, or None when they are known only at run time: literals, constants (the
    module's or another ingest module's), list()/tuple()/sorted() of them, and D["registry_ids"] of a module-level
    dict D."""
    if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in ("list", "tuple", "sorted") \
            and len(v.args) == 1:
        return _ids(v.args[0], mod, mods)
    if isinstance(v, (ast.Name, ast.Attribute)):
        return _lookup(v, mod, mods, "consts")[1]
    if isinstance(v, ast.Subscript) and isinstance(v.slice, ast.Constant) and v.slice.value == KEY:
        return _lookup(v.value, mod, mods, "dicts")[1]
    if isinstance(v, (ast.List, ast.Tuple)):
        out = []
        for e in v.elts:
            if isinstance(e, ast.Constant) and isinstance(e.value, str):
                out.append(e.value)
                continue
            found, ids = _lookup(e, mod, mods, "consts")
            if not found:
                return None
            out += ids
        return out
    return None


def _unpacked(node: ast.Dict, mod: _Module, mods: dict) -> list[str]:
    """The ids of module-level dicts a dict literal unpacks with ** ({**SHARED_META, ...})."""
    out = []
    for k, v in zip(node.keys, node.values):
        if k is None:
            found, ids = _lookup(v, mod, mods, "dicts")
            if found and ids:
                out += ids
    return out


def modules(ingest: Path = INGEST) -> dict[str, _Module]:
    """Every ingest module, with its module-level dicts that name registry ids (a literal key, dict(registry_ids=),
    or ** of a dict defined above it, its own or imported)."""
    stems = {p.stem for p in ingest.glob("*.py")}
    mods = {p.stem: _Module(p, stems) for p in sorted(ingest.glob("*.py"))}
    for _ in range(3):                                      # a dict that unpacks another module's, defined later
        for mod in mods.values():
            for node in mod.tree.body:
                if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
                    continue
                given = _given(node.value)
                if given:
                    mod.dicts[node.targets[0].id] = _ids(given[0], mod, mods)
                elif isinstance(node.value, ast.Dict) and _unpacked(node.value, mod, mods):
                    mod.dicts[node.targets[0].id] = _unpacked(node.value, mod, mods)
    return mods


def written_ids(ingest: Path = INGEST) -> tuple[dict[str, set[str]], dict[str, list[int]]]:
    """({module: the registry ids it writes}, {module: lines where the ids are known only at run time}). A dict that
    unpacks a module-level dict naming ids counts those ids for the module that unpacks it too."""
    mods = modules(ingest)
    known, dynamic = {}, {}
    for stem, mod in mods.items():
        for node in ast.walk(mod.tree):
            for v in _given(node):
                ids = _ids(v, mod, mods)
                if ids is None:
                    dynamic.setdefault(stem, []).append(v.lineno)
                else:
                    known.setdefault(stem, set()).update(ids)
            if isinstance(node, ast.Dict) and _unpacked(node, mod, mods):
                known.setdefault(stem, set()).update(_unpacked(node, mod, mods))
    return known, dynamic


@pytest.fixture(scope="module")
def registry() -> dict:
    return S.load_registry()


@pytest.fixture(scope="module")
def scan():
    return written_ids()


def test_every_registry_id_an_ingester_writes_has_a_row(registry, scan):
    known, _ = scan
    assert sum(len(v) for v in known.values()) > 120          # the scan reads the modules (129 ids on 2026-12-09)
    assert {m: sorted(i for i in ids if i not in registry) for m, ids in known.items()
            if any(i not in registry for i in ids)} == {}


def test_the_gap_this_closes(registry, scan):
    known, _ = scan
    before = {k: v for k, v in registry.items() if k not in {rid for _, rid, *_ in ADDED}}
    assert {m: sorted(i for i in ids if i not in before) for m, ids in known.items()
            if any(i not in before for i in ids)} == {m: [rid] for _, rid, _, m, _ in ADDED}


def test_ids_known_only_at_run_time_are_the_feeds_own(registry, scan):
    """A module in DYNAMIC writes the feed's own id; each feed id it or a module that uses it names has its own row. A
    new run-time form fails here until it is listed with how its id is chosen."""
    _, dynamic = scan
    assert set(dynamic) == set(DYNAMIC)
    feeds = {}
    for p in sorted(INGEST.glob("*.py")):
        text = p.read_text()
        if p.stem not in DYNAMIC and not any(re.search(rf"\b{m}\b", text) for m in DYNAMIC):
            continue
        for sid in re.findall(r'^[A-Z_]*SOURCE_ID\s*=\s*["\']([a-z0-9-]+)["\']', text, re.M) + \
                re.findall(r'["\']source_id["\']\s*:\s*["\']([a-z0-9-]+)["\']', text):
            feeds.setdefault(sid, p.stem)
    assert len(feeds) >= 25
    assert {sid: m for sid, m in feeds.items() if sid not in registry} == {}


def test_every_alias_names_a_row(registry):
    assert {sid: i for sid, ids in S.REGISTRY_ALIASES.items() for i in ids if i not in registry} == {}


def _rr():
    spec = importlib.util.spec_from_file_location("registry_rows_from_research",
                                                  ROOT / "scripts" / "registry_rows_from_research.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("area, rid, feed, module, const", ADDED)
def test_each_added_row_is_its_research_row_named_as_its_feed(registry, area, rid, feed, module, const):
    rr = _rr()
    research = next(r for r in json.loads((ROOT / "research" / area / "sources.json").read_text()) if r["id"] == rid)
    assert research["status"] == "used" and rr.wanted(research)
    mod = importlib.import_module(f"ingest.{module}")
    named = getattr(mod, const)
    assert rid in ([named] if isinstance(named, str) else named)
    assert rid in registry[feed]["registry_ids"]
    row = registry[rid]
    assert row["name"] == registry[feed]["name"]                 # one source, one name
    # the script's row, with the feed's name, a declaration line and (Wyoming) a page a reader can open for a homepage
    text = (ROOT / "data" / "sources" / f"{rid}.yaml").read_text()
    made = rr.render(research, area)
    made = re.sub(r"^name: .*$", "name: " + json.dumps(row["name"], ensure_ascii=False), made, count=1, flags=re.M)
    made = "raw_fields: {reporter_contact: [], customer_identifier: [], description: []}\n" + made
    if rid == "wy-deq-spills-portal":
        made = made.replace('homepage: "https://deqspills-api.wyo.gov/PublicReport/GetIncidentPublicReport"',
                            f'homepage: "{registry[feed]["homepage"]}"')
    assert text == made


@pytest.mark.parametrize("area, rid, feed, module, const", ADDED)
def test_each_added_row_has_its_feeds_and_its_research_types(registry, area, rid, feed, module, const):
    """The row's own event types and states, read directly: the same as its feed row's and its research entry's.
    merged_registry joins a row's types with its feed row's, so a type the row left out did not show there (Jackson's
    row had "sso" alone while its feed row and reports carry bypasses too; review 2026-12-09)."""
    research = next(r for r in json.loads((ROOT / "research" / area / "sources.json").read_text()) if r["id"] == rid)
    row, feed_row = registry[rid], registry[feed]
    assert row["event_types"] == feed_row["event_types"] == research["event_types"] == _rr().event_types_of(research)
    assert row["states"] == feed_row["states"] == [research["jurisdiction"]]


@pytest.mark.parametrize("area, rid, feed, module, const", ADDED)
def test_the_feed_covers_what_it_did(registry, area, rid, feed, module, const):
    """The row changes no feed's states, types, expected cadence or Record details declaration: it is a name on
    /sources/ and an id in the feed's registry_ids."""
    before = {k: v for k, v in registry.items() if k != rid}
    meta = {"registry_ids": [rid]}
    b, a = S.merged_registry(feed, meta, before), S.merged_registry(feed, meta, registry)
    assert a["ids"] == b["ids"] + [rid]
    assert {k: v for k, v in a.items() if k != "ids"} == {k: v for k, v in b.items() if k != "ids"}
    health = {"registry_ids": [r["id"] for r in S.registry_rows(feed, meta, registry)]}
    assert X.feed_raw_fields(feed, health, registry) == X.feed_raw_fields(feed, health, before)


# ---------------------------------------------------------------- the ids feed rows name (the guard's first finding)

def _research(area: str, rid: str) -> dict:
    return next(r for r in json.loads((ROOT / "research" / area / "sources.json").read_text()) if r["id"] == rid)


@pytest.mark.parametrize("area, rid, feed, name", FEED_ROW_ADDED)
def test_each_row_a_feed_row_names_is_its_research_row(registry, area, rid, feed, name):
    rr = _rr()
    research = _research(area, rid)
    assert research["status"] == "used" and rr.wanted(research)
    assert rid in registry[feed]["registry_ids"]
    row = registry[rid]
    assert row["name"] == (name or registry[feed]["name"])
    assert row["homepage"] == registry[feed]["homepage"] == rr.HOMEPAGES[rid]
    text = (ROOT / "data" / "sources" / f"{rid}.yaml").read_text()
    made = rr.render(research, area)
    made = re.sub(r"^name: .*$", "name: " + json.dumps(row["name"], ensure_ascii=False), made, count=1, flags=re.M)
    made = made.replace("states: " + json.dumps([research["jurisdiction"]]),
                        "states: " + json.dumps(research["jurisdiction"].split(",")))
    assert text == "raw_fields: {reporter_contact: [], customer_identifier: [], description: []}\n" + made


@pytest.mark.parametrize("area, rid, feed, name", FEED_ROW_ADDED)
def test_each_such_row_holds_what_its_research_says_within_its_feed(registry, area, rid, feed, name):
    research = _research(area, rid)
    row, feed_row = registry[rid], registry[feed]
    assert row["event_types"] == _rr().event_types_of(research) and set(row["event_types"]) <= set(feed_row["event_types"])
    assert row["states"] == research["jurisdiction"].split(",") and set(row["states"]) <= set(feed_row["states"])
    assert row["role"] == feed_row["role"] == research["role"]


@pytest.mark.parametrize("area, rid, feed, name", FEED_ROW_ADDED)
def test_such_a_row_changes_nothing_its_feed_covers(registry, area, rid, feed, name):
    """States, types and expected cadence merged over the feed's rows, and its Record details declaration, are as they
    were without the row: the row is a name on /sources/ and an id the feed's registry_ids already held."""
    before = {k: v for k, v in registry.items() if k != rid}
    b, a = S.merged_registry(feed, {}, before), S.merged_registry(feed, {}, registry)
    assert a["ids"] == b["ids"] + [rid]
    assert {k: v for k, v in a.items() if k != "ids"} == {k: v for k, v in b.items() if k != "ids"}
    health = {"registry_ids": a["ids"]}
    assert X.feed_raw_fields(feed, health, registry) == X.feed_raw_fields(feed, health, before)
    assert S.registry_ids_without_rows({feed: {"meta": {}}}, before) == {feed: [rid]}


def test_the_guard_finds_no_id_without_a_row(registry, scan):
    """What the status build's guard would log, over every feed row, every alias, and every id the scan finds an
    ingester writing (one events file per module, its meta naming those ids): nothing."""
    known, _ = scan
    files = {sid: {"meta": {}} for sid in registry} | {sid: {"meta": {}} for sid in S.REGISTRY_ALIASES}
    files |= {f"module:{m}": {"meta": {"registry_ids": sorted(ids)}} for m, ids in known.items()}
    assert sum(bool(r.get("registry_ids")) for r in registry.values()) > 50
    assert S.registry_ids_without_rows(files, registry) == {}


# ---------------------------------------------------------------- the scan's paths, and the build's guard

def test_the_scan_follows_shared_meta_subscripts_and_setdefault(tmp_path):
    """Forms an ingester could hand its ids through: a module-level dict unpacked with ** (its own, imported by name
    or read as module.NAME), D["registry_ids"], meta["registry_ids"] = ..., setdefault and update(registry_ids=)."""
    (tmp_path / "shared_meta.py").write_text('IDS = ["row-b"]\nBASE = {"registry_ids": ["row-a"], "x": 1}\n'
                                             'MORE = {**BASE, "y": 2}\n')
    (tmp_path / "reader.py").write_text(
        "from shared_meta import BASE\nfrom ingest import shared_meta as S\nimport shared_meta\n"
        "def run(source):\n"
        "    a = {**BASE, 'n': 1}\n"
        "    b = {**S.MORE}\n"
        "    c = {}\n"
        "    c['registry_ids'] = S.IDS\n"
        "    c.setdefault('registry_ids', ['row-c'])\n"
        "    c.update(registry_ids=[shared_meta.IDS[0]])\n"          # not a constant: known only at run time
        "    d = {'registry_ids': BASE['registry_ids'] }\n"
        "    e = {}\n"
        "    e['registry_ids'] = [source]\n")
    (tmp_path / "plain.py").write_text("META = {'registry_ids': ['row-d']}\ndef run():\n    return {**META}\n")
    known, dynamic = written_ids(tmp_path)
    assert known == {"shared_meta": {"row-a"}, "reader": {"row-a", "row-b", "row-c"}, "plain": {"row-d"}}
    assert {m: sorted(lines) for m, lines in dynamic.items()} == {"reader": [10, 13]}


def test_the_guard_finds_ids_with_no_row_by_feed():
    registry = {"feed-a": {"id": "feed-a", "registry_ids": ["row-a", "row-gone"]}, "row-a": {"id": "row-a"},
                "row-b": {"id": "row-b"}}
    files = {"feed-a": {"meta": {"registry_ids": ["row-b", "row-missing", "row-missing"]}},
             "feed-b": {"meta": {"registry_ids": ["feed-b"]}},               # its own id: many feeds have no row
             "feed-c": {"meta": {}}, "ri-nbc": {}}
    got = S.registry_ids_without_rows(files, registry)
    assert got == {"feed-a": ["row-missing", "row-gone"],
                   "ri-nbc": [i for i in S.REGISTRY_ALIASES["ri-nbc"]]}          # the alias table's ids too
    # what registry_rows gives is unchanged: the rows that exist
    assert [r["id"] for r in S.registry_rows("feed-a", files["feed-a"]["meta"], registry)] == ["feed-a", "row-b", "row-a"]


def test_the_build_counts_and_logs_ids_with_no_row_and_goes_on(tmp_path, monkeypatch, capsys):
    from tests.test_status import NOW, TEST_RULES, ev, iso, world
    monkeypatch.setattr(S, "_RULES", TEST_RULES)
    rec = ev("1", status="ended", started_at=iso(NOW - timedelta(hours=5)), ended_at=iso(NOW - timedelta(hours=4)))
    for sid, meta, recs in [("ma-test", {"registry_ids": ["ma-test-row", "ma-no-such-row"]}, [rec]),
                            ("ma-other", {}, [])]:
        (tmp_path / f"{sid}.json").write_text(json.dumps({"source_id": sid, "ok": True, "last_ok_at": iso(NOW),
                                                          "meta": meta, "records": recs}))
    kw = world(tmp_path)
    kw["registry"] = {"ma-test-row": {"id": "ma-test-row", "states": ["MA"], "event_types": ["cso"]},
                      "ma-other": {"id": "ma-other", "registry_ids": ["ma-gone"]}}
    st, _ = S.build(now=NOW, write=False, placement_cache=False, **kw)
    assert st["registry_ids_without_row"] == {"ma-other": ["ma-gone"], "ma-test": ["ma-no-such-row"]}
    assert st["counts"]["registry_ids_without_row"] == 2
    assert st["sources"]["ma-test"]["registry_ids"] == ["ma-test-row"] and st["counts"]["events"] == 1
    out = capsys.readouterr().out
    assert ("status: 2 registry id(s) with no registry row, by feed (not counted in the feed's coverage): "
            "{'ma-other': ['ma-gone'], 'ma-test': ['ma-no-such-row']}") in out
