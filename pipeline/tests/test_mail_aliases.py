"""A list signed up again with another address (data/mail-lists.json spec.aliases): mail to the alias is read, filed
and counted as the list's own. Springfield's alerts were signed up again with springfieldma@ on 2026-12-06 after no
mail to springfield@ ever arrived; without the alias every message to the new address was kept as unknown_list."""
from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

from mailfeed import read as R
from tests import mail_feed_world as W

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 6, 2, 0, tzinfo=UTC)


def lists_with_alias() -> dict:
    lists = copy.deepcopy(W.LISTS)
    lists["springfield"]["aliases"] = ["springfieldma"]
    return lists


def springfield_raws() -> dict[str, bytes]:
    return {mid: raw for mid, lid, _, raw in W.messages() if lid == "springfield"}


def rows_to(local_part: str) -> tuple[list[dict], dict]:
    rows, raws = [], {}
    for mid, raw in springfield_raws().items():
        key = f"email/2026/12/06/{mid}.eml"
        rows.append({"id": f"{local_part}-{mid}", "received_at": "2026-12-06T01:30:00Z", "list_id": local_part,
                     "raw_key": key, "size": len(raw)})
        raws[key] = raw
    return rows, raws


def test_resolve_list_names_the_list_for_its_id_and_its_aliases():
    lists = lists_with_alias()
    assert R.resolve_list(lists, "springfield") == ("springfield", lists["springfield"])
    assert R.resolve_list(lists, "springfieldma") == ("springfield", lists["springfield"])
    assert R.resolve_list(lists, "stranger") == (None, None)
    assert R.resolve_list(lists, "") == (None, None)
    assert R.resolve_list(lists, None) == (None, None)


def test_mail_to_the_alias_is_read_and_filed_as_the_lists_own():
    lists = lists_with_alias()
    rows, raws = rows_to("springfieldma")
    index: dict = {}
    stats = R.update_index(index, rows, W.FakeTransport(rows, raws), lists, None, now=NOW)
    assert stats["read"] == 2
    entries = index["messages"]
    assert {e["list_id"] for e in entries.values()} == {"springfield"}
    assert {e["result"] for e in entries.values()} == {"notice"}
    assert all(e["trust"] == "operator" for e in entries.values())
    files = R.inbox_files(index, lists, NOW)
    doc = files["ma-swsc-cso-email"]
    assert doc["list_id"] == "springfield"
    assert len(doc["entries"]) == 2
    assert sum(len(e["records"]) for e in doc["entries"]) >= 2


def test_the_same_mail_without_the_alias_stays_an_unknown_address():
    rows, raws = rows_to("springfieldma")
    index: dict = {}
    R.update_index(index, rows, W.FakeTransport(rows, raws), copy.deepcopy(W.LISTS), None, now=NOW)
    assert {e["result"] for e in index["messages"].values()} == {"unknown_list"}
    assert {e["list_id"] for e in index["messages"].values()} == {"springfieldma"}
    assert R.inbox_files(index, copy.deepcopy(W.LISTS), NOW)["ma-swsc-cso-email"]["entries"] == []


def test_mail_read_before_the_alias_existed_is_read_again_under_the_list():
    rows, raws = rows_to("springfieldma")
    index: dict = {}
    R.update_index(index, rows, W.FakeTransport(rows, raws), copy.deepcopy(W.LISTS), None, now=NOW)
    tr = W.FakeTransport(rows, raws)
    stats = R.update_index(index, rows, tr, lists_with_alias(), None, now=NOW)
    assert stats["read"] == 2 and tr.reads == 2
    assert {(e["list_id"], e["result"]) for e in index["messages"].values()} == {("springfield", "notice")}


def test_an_unknown_address_next_to_an_alias_stays_unknown():
    lists = lists_with_alias()
    rows, raws = rows_to("springfieldmass")
    index: dict = {}
    R.update_index(index, rows, W.FakeTransport(rows, raws), lists, None, now=NOW)
    assert {e["result"] for e in index["messages"].values()} == {"unknown_list"}


def test_the_lists_file_names_springfieldma_and_no_alias_twice():
    lists = json.loads((ROOT / "data" / "mail-lists.json").read_text())["lists"]
    assert "springfieldma" in lists["springfield"]["aliases"]
    seen: dict[str, str] = {}
    for lid, spec in lists.items():
        for a in spec.get("aliases") or []:
            assert a not in lists, f"{a} is both a list and an alias of {lid}"
            assert a not in seen, f"{a} is an alias of both {seen.get(a)} and {lid}"
            assert a == a.lower() and "@" not in a, f"{a}: an alias is an address's local part"
            seen[a] = lid
