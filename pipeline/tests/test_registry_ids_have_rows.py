"""Every registry id an ingester writes has a registry row (2026-12-09).

An events file's meta may name the registry rows its feed reads ("registry_ids"); status.registry_rows looks each one up
in data/sources and skips, without a word, an id with no row. Four ingesters named such ids: dc_water_sso
("dc-dcwater-sso-csv"), ms_jxn_sewer_quarterly ("ms-jxn-water"), sc_des_overflows ("sc-des-sso-database") and
wy_deq_spills ("wy-deq-spills-portal"); their feed rows listed the same ids. Each is a research row with status "used"
and role "events" (research/<st>/sources.json) that scripts/registry_rows_from_research.py writes a row for, and none
had been written. They now have rows, made by that script's render() and named as the feed row that reads them (one
source, one name), so /sources/ lists them and the export carries them among the feed's registry_ids.

The ids are read from the code (ast), not from events files (data/build is not in git): every `"registry_ids": [...]`
key and `registry_ids=` argument whose ids are literals or module constants. A few modules write the feed's own id,
known only at run time (a shared reader called per feed, the generic runner's row); DYNAMIC lists them, and the feed ids
those modules and their callers name must each have a row of their own.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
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


def _ids(v: ast.AST, consts: dict) -> list[str] | None:
    """The ids a registry_ids value names, or None when they are known only at run time."""
    if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in ("list", "tuple", "sorted") \
            and len(v.args) == 1:
        return _ids(v.args[0], consts)
    if isinstance(v, ast.Name):
        return consts.get(v.id)
    if isinstance(v, (ast.List, ast.Tuple)):
        out = []
        for e in v.elts:
            if isinstance(e, ast.Constant) and isinstance(e.value, str):
                out.append(e.value)
            elif isinstance(e, ast.Name) and e.id in consts:
                out += consts[e.id]
            else:
                return None
        return out
    return None


def written_ids() -> tuple[dict[str, set[str]], dict[str, list[int]]]:
    """({module: the registry ids it writes}, {module: lines where the ids are known only at run time})."""
    known, dynamic = {}, {}
    for p in sorted(INGEST.glob("*.py")):
        tree = ast.parse(p.read_text())
        consts = _constants(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                values = [v for k, v in zip(node.keys, node.values)
                          if isinstance(k, ast.Constant) and k.value == "registry_ids"]
            elif isinstance(node, ast.Call):
                values = [k.value for k in node.keywords if k.arg == "registry_ids"]
            else:
                continue
            for v in values:
                ids = _ids(v, consts)
                if ids is None:
                    dynamic.setdefault(p.stem, []).append(v.lineno)
                else:
                    known.setdefault(p.stem, set()).update(ids)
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
