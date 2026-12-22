"""The draft "2a3" (UNRELEASED), held to its conformance corpus, every layer of it.

``tests/fixtures/needs_json_2a3_draft_conformance.toml`` is the executable half of
``design/v2a3-draft.md``, in six layers: ``document`` (the reader: the table, and the
"2a2" cases carried over), ``git-config`` (rules 16 and 6, and what rule 15's
work-tree test reads of the configuration files), ``entry`` (rules 5 to 7 and
17 on what rule 15 read, and rule 16.9's remote left out; the rest of rule 15 is pinned per
tool, by sphinx-needs' ``test_git_files.py``), ``decision`` (rule 17: whether the work
tree is read at all, ``_origins.reads_the_work_tree``), ``copy`` (rules 10, 13, 14 and
20 to 24) and ``root`` (rules 24, 27, 28, 30 and 31: the root each hop is written with and
the entry that names it, ``_origins.root_hops``). The draft is reached through the private switch only (``reader._UNRELEASED_DRAFTS``
added to ``reader._DRAFTS``), and its rules are the private ``ub_needs_exchange._origins``.

Asserted: every case's outcome; the number of cases, and of each layer's, so that a trimmed
corpus is red; that every layer RAN every case, with its comparisons COUNTED as they are
made (each goes through one check, :class:`_Checks`, which counts it and records the
expectation it compares), so that a runner that skips a case, compares nothing, or leaves
out an expectation the case states is red; a self-test that feeds each expectation the
corpus states a WRONG value and asserts that the runner fails on that expectation, so
that a runner comparing a value with itself, or with the expectation it was given, is red
(no count can see that), and, where that wrong value has another structure, a second one
of the same structure with one leaf changed or two items swapped, so that a runner
comparing a projection of the two values (their keys, their lengths, one part) is red
too; and, over every ``copy`` case's output, that no written origin
holds userinfo, a query, a fragment, a ``file:`` URL, an absolute path or a credential
(the contract's leak fence). Values whose key order a rule fixes are read from their JSON
text and compared in order. The "2a2" runner (``test_draft_conformance.py``) and its corpus
are not touched.
"""

from __future__ import annotations

import copy
import json
import tomllib
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from ub_needs_exchange import ExchangeError, Version, _origins, load, parse, reader

CORPUS_PATH = (
    Path(__file__).parent / "fixtures" / "needs_json_2a3_draft_conformance.toml"
)

#: The number of ``[[case]]`` rows of each layer the corpus carries. Raising one is the
#: normal consequence of adding a case; lowering one needs a reason in the commit message.
EXPECTED_LAYER_COUNTS = {
    "document": 101,
    "git-config": 158,
    "entry": 41,
    "decision": 13,
    "copy": 43,
    "root": 55,
}

CASE_KEYS = {
    "document": {"name", "why", "layer", "json", "options", "expect"},
    "git-config": {
        "name",
        "why",
        "layer",
        "config",
        "config_bytes",
        "config_worktree",
        "linked",
        "expect",
    },
    "entry": {"name", "why", "layer", "read", "told", "expect"},
    "decision": {"name", "why", "layer", "told", "expect"},
    "copy": {"name", "why", "layer", "own", "writer", "reads", "options", "expect"},
    "root": {"name", "why", "layer", "entry", "reads", "hops", "expect"},
}
OPTION_KEYS = {"document": {"version", "drafts"}, "copy": {"source"}}
EXPECT_KEYS = {
    "document": {
        "error",
        "diagnostics",
        "origins",
        "name",
        "records",
        "source",
        "keys",
        "absent",
        "unset",
        "nulls",
        "part_order",
    },
    "git-config": {"url", "remote", "dropped", "worktree", "refused"},
    "entry": {"entry", "findings"},
    "decision": {"reads"},
    "copy": {"origins", "hops"},
    "root": {"hops", "entry", "findings"},
}
READ_KEYS = {"commit", "branch", "origin_url", "origin_dropped", "shallow", "repo_path"}
WRITER_KEYS = {"key", "entry", "srcdir"}
READS_KEYS = {"label", "prefix", "write", "document"}
HOP_KEYS = {"origin", "root", "path", "found"}
#: What a ``root`` case states of a work tree other than the source directory's.
FOUND_KEYS = {
    "tree",
    "commit",
    "branch",
    "origin_url",
    "origin_dropped",
    "shallow",
    "path",
}

#: The drafts a ``document`` case is read with when its ``options`` name none.
DEFAULT_DRAFTS = ("2a3",)

#: The writer's ``project`` in every ``entry`` case.
ENTRY_PROJECT = {"name": "fw", "version": "1.0"}


def _corpus() -> list[dict[str, Any]]:
    with CORPUS_PATH.open("rb") as handle:
        return tomllib.load(handle)["case"]


CASES = _corpus()


@pytest.fixture(autouse=True)
def _unreleased() -> Iterator[None]:
    """The private switch: "2a3" is read as if it were released."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(reader, "_DRAFTS", reader._DRAFTS | reader._UNRELEASED_DRAFTS)
        yield


def _ordered(value: Any) -> str:
    """A JSON value as text, its key order kept: what an order-sensitive comparison
    compares (and as JSON values, so that a boolean is not a number nor an integer a
    float)."""
    return json.dumps(value, ensure_ascii=False)


def _as_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True)


def test_the_corpus_still_has_every_case() -> None:
    counted = Counter(case["layer"] for case in CASES)
    assert dict(counted) == EXPECTED_LAYER_COUNTS, (
        f"{CORPUS_PATH.name} carries {dict(counted)}, expected "
        f"{EXPECTED_LAYER_COUNTS}. Adding a case means raising its layer's count; "
        "anything else means cases were lost."
    )


def test_every_case_name_is_unique() -> None:
    names = Counter(case["name"] for case in CASES)
    assert [name for name, count in names.items() if count > 1] == []


def test_every_case_is_well_formed() -> None:
    """Only keys the header defines for the case's layer."""
    for case in CASES:
        name, layer = case["name"], case["layer"]
        assert layer in CASE_KEYS, name
        assert set(case) <= CASE_KEYS[layer], name
        assert case["why"], name
        assert set(case.get("options", {})) <= OPTION_KEYS.get(layer, set()), name
        expect = case["expect"]
        assert set(expect) <= EXPECT_KEYS[layer], name
        if layer == "document":
            for key in ("unset", "nulls", "part_order"):
                assert all(expect.get(key, {}).values()), f"{name}: an empty {key}"
            if "error" in expect:
                assert set(expect) == {"error"}, name
            else:
                assert "diagnostics" in expect, name
        elif layer == "git-config":
            assert ("config" in case) != ("config_bytes" in case), name
            # a remote is reduced from a url: none without one; an insteadOf is a
            # cause only beside a url, an include with or without one (16.9)
            assert "url" in expect or "remote" not in expect, name
            assert "url" in expect or expect.get("dropped") in (None, "include"), name
            assert expect.get("refused", True) is True, name
        elif layer == "entry":
            assert set(case.get("read", {})) <= READ_KEYS, name
            assert {"entry", "findings"} == set(expect), name
        elif layer == "decision":
            assert set(expect) == {"reads"}, name
            assert isinstance(expect["reads"], bool), name
        elif layer == "root":
            assert isinstance(case["reads"], bool), name
            assert {"hops", "findings"} <= set(expect), name
            # the finished entry is the given one's, and a project is named or not
            assert ("entry" in case) == ("entry" in expect), name
            assert len(expect["hops"]) == len(case["hops"]), name
            for hop in case["hops"]:
                assert set(hop) <= HOP_KEYS, name
                found = hop.get("found", "source")
                if found != "source":
                    assert "tree" in found, name
                    assert set(found) <= FOUND_KEYS, name
            assert all(set(hop) <= {"root", "path"} for hop in expect["hops"]), name
        else:
            assert set(case["writer"]) <= WRITER_KEYS, name
            assert ("key" in case["writer"]) == ("entry" in case["writer"]), name
            assert "srcdir" in case["writer"], name
            assert all(set(r) == READS_KEYS for r in case.get("reads", [])), name
            assert "hops" in expect, name


def test_the_corpus_header_records_where_it_is_canonical() -> None:
    header = CORPUS_PATH.read_text(encoding="utf-8")
    assert (
        "packages/ub-needs-exchange/tests/fixtures/needs_json_2a3_draft_conformance.toml"
        in header
    )
    assert "EXPERIMENTAL and UNRELEASED" in header


# ----------------------------------------------------------------------------- the layers


class _Mismatch(AssertionError):
    """A compared value is not the expected one: ``key`` names the expectation."""

    def __init__(self, key: str, found: Any, expected: Any) -> None:
        super().__init__(f"{key}: found {found!r}, expected {expected!r}")
        self.key = key


class _Checks:
    """The comparisons one run of a layer runner makes, COUNTED: each goes through
    :meth:`equal`, which counts it, records the expectation it checks, and raises
    :class:`_Mismatch` naming that expectation when the two values differ."""

    def __init__(self) -> None:
        self.count = 0
        self.keys: set[str] = set()

    def equal(self, key: str, found: Any, expected: Any) -> None:
        self.count += 1
        self.keys.add(key)
        if found != expected:
            raise _Mismatch(key, found, expected)


#: The expectations a layer's runner compares whether or not a case states them (an
#: absent one expects nothing: no url, no remote, no table).
ALWAYS_COMPARED = {
    "document": set(),
    "git-config": {"url", "remote", "dropped", "worktree", "refused"},
    "entry": {"entry", "findings"},
    "decision": {"reads"},
    "copy": {"origins", "hops"},
    "root": {"hops", "entry", "findings"},
}


def _compared(case: dict[str, Any]) -> set[str]:
    """The expectations a run of ``case`` must compare: every one it states, and those
    its layer always compares."""
    return set(case["expect"]) | ALWAYS_COMPARED[case["layer"]]


def _read_version(case: dict[str, Any], text: str | Path) -> Version:
    options = case.get("options", {})
    document = load(text) if isinstance(text, Path) else parse(text)
    return document.select_version(
        options.get("version"), drafts=options.get("drafts", DEFAULT_DRAFTS)
    )


def _document(case: dict[str, Any], text: str | Path, checks: _Checks) -> None:
    expect = case["expect"]
    if "error" in expect:
        with pytest.raises(ExchangeError) as info:
            _read_version(case, text)
        checks.equal("error", info.value.code, expect["error"])
        return

    version = _read_version(case, text)
    records = version.records()
    by_key = {record.key: record for record in records}
    found = [*version.diagnostics, *(d for r in records for d in r.diagnostics)]
    checks.equal(
        "diagnostics",
        Counter((d.code, d.path) for d in found),
        Counter((d["code"], d["path"]) for d in expect["diagnostics"]),
    )
    if "origins" in expect:
        checks.equal(
            "origins",
            _ordered(dict(version._origins)),
            _ordered(json.loads(expect["origins"])),
        )
    if "name" in expect:
        checks.equal("name", version.name, expect["name"])
    if "keys" in expect:
        checks.equal("keys", [record.key for record in records], expect["keys"])
    for key, fields in expect.get("records", {}).items():
        assert key in by_key, f"no record {key!r} was read"
        assert set(fields) <= set(by_key[key].fields)
        checks.equal(
            "records",
            _as_json({name: by_key[key].fields[name] for name in fields}),
            _as_json(fields),
        )
    for key, hops in expect.get("source", {}).items():
        assert key in by_key, f"no record {key!r} was read"
        checks.equal("source", _as_json(list(by_key[key].source)), _as_json(hops))
    for key in expect.get("absent", []):
        checks.equal("absent", key in by_key, False)
    for key, names in expect.get("unset", {}).items():
        assert key in by_key, f"no record {key!r} was read"
        checks.equal("unset", sorted(set(names) & set(by_key[key].fields)), [])
    for key, ids in expect.get("part_order", {}).items():
        assert key in by_key, f"no record {key!r} was read"
        checks.equal("part_order", list(by_key[key].fields["parts"]), ids)
    for key, names in expect.get("nulls", {}).items():
        assert key in by_key, f"no record {key!r} was read"
        fields = by_key[key].fields
        checks.equal(
            "nulls",
            {name: name in fields and fields[name] is None for name in names},
            dict.fromkeys(names, True),
        )


def _config_bytes(case: dict[str, Any]) -> bytes:
    if "config" in case:
        return case["config"].encode("utf-8")
    return case["config_bytes"].encode("latin-1")


def _git_config(case: dict[str, Any], checks: _Checks) -> None:
    expect = case["expect"]
    common = _config_bytes(case)
    read: list[str] = []

    def config_worktree() -> bytes | None:
        read.append("config.worktree")
        text = case.get("config_worktree")
        return None if text is None else text.encode("utf-8")

    found = _origins._work_tree_config(
        common, config_worktree, linked=case.get("linked", False)
    )
    assert len(read) <= 1, "config.worktree is read at most once"
    url = found.url
    if "config_worktree" not in case:
        # one file: the url its own rule-16 reading gives, byte for byte
        assert url == _origins.config_remote_url(common)
    checks.equal("url", url, expect.get("url"))
    remote = None if url is None else _origins.reduce_remote(url)
    checks.equal("remote", remote, expect.get("remote"))
    if remote is not None:
        assert list(remote) == ["host", "path"]
    checks.equal("dropped", found.dropped, expect.get("dropped"))
    worktree = None if found.worktree is None else found.worktree.decode("utf-8")
    checks.equal("worktree", worktree, expect.get("worktree"))
    checks.equal("refused", found.refused, expect.get("refused", False))


def _entry(case: dict[str, Any], checks: _Checks) -> None:
    expect = case["expect"]
    entry, findings = _origins.own_entry(
        ENTRY_PROJECT, case.get("read"), case.get("told", {})
    )
    checks.equal("entry", _ordered(entry), _ordered(json.loads(expect["entry"])))
    checks.equal("findings", sorted(map(list, findings)), sorted(expect["findings"]))


def _decision(case: dict[str, Any], checks: _Checks) -> None:
    checks.equal(
        "reads",
        _origins.reads_the_work_tree(case.get("told", {})),
        case["expect"]["reads"],
    )


def copy_run(
    case: dict[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, list[str]]]:
    """A ``copy`` case's table and written hop origins: each upstream file read by the
    reader (``Version._origins``, ``Record.source``), each hop's held entry by rule 13,
    and the copy by rules 20 to 24."""
    writer = case["writer"]
    source = case.get("options", {}).get("source", True)
    records: list[tuple[str, list[tuple[str, Any]], bool]] = []
    for read in case.get("reads", []):
        version = parse(read["document"]).select_version(None, drafts=("2a2", "2a3"))
        project = version.data.get("project")
        name = project.get("name") if isinstance(project, dict) else None
        name = name if isinstance(name, str) and name else None
        by_key = {record.key: record for record in version.records()}
        for record_id in read["write"]:
            hops = by_key[record_id].source
            held = _origins.hold(version._origins, name, hops)
            # the origin each hop is held with: stated, or filled as a reader fills it
            keys = [hop.get("origin", name or read["label"]) for hop in hops]
            records.append(
                (
                    read["prefix"] + record_id,
                    list(zip(keys, held, strict=True)) if source else [],
                    source,
                )
            )
    records.extend((record_id, [], source) for record_id in case.get("own", []))
    own = json.loads(writer["entry"]) if "entry" in writer else None
    return _origins.copy_origins(writer.get("key"), own, records, writer["srcdir"])


def _copy(case: dict[str, Any], checks: _Checks) -> None:
    expect = case["expect"]
    table, hops = copy_run(case)
    checks.equal(
        "origins",
        None if table is None else _ordered(table),
        _ordered(json.loads(expect["origins"])) if "origins" in expect else None,
    )
    checks.equal("hops", hops, expect["hops"])


def _root(case: dict[str, Any], checks: _Checks) -> None:
    expect = case["expect"]
    given = json.loads(case["entry"]) if "entry" in case else None
    before = _ordered([given, case["hops"]])
    hops, entry, findings = _origins.root_hops(given, case["reads"], case["hops"])
    assert _ordered([given, case["hops"]]) == before, "an input is changed"
    checks.equal(
        "hops",
        [
            {key: value for key, value in (("root", root), ("path", path)) if value}
            for root, path in hops
        ],
        expect["hops"],
    )
    checks.equal(
        "entry",
        None if entry is None else _ordered(entry),
        _ordered(json.loads(expect["entry"])) if "entry" in expect else None,
    )
    checks.equal("findings", sorted(map(list, findings)), sorted(expect["findings"]))


_RUNNERS = {
    "document": lambda case, checks: _document(case, case["json"], checks),
    "git-config": _git_config,
    "entry": _entry,
    "decision": _decision,
    "copy": _copy,
    "root": _root,
}


def _run(case: dict[str, Any]) -> _Checks:
    """Run ``case`` through its layer's runner; the comparisons it made."""
    checks = _Checks()
    _RUNNERS[case["layer"]](case, checks)
    return checks


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_case(case: dict[str, Any]) -> None:
    checks = _run(case)
    assert checks.count > 0
    assert checks.keys == _compared(case)


@pytest.mark.parametrize(
    "case",
    [case for case in CASES if case["layer"] == "document"],
    ids=[case["name"] for case in CASES if case["layer"] == "document"],
)
def test_document_case_read_from_a_file(case: dict[str, Any], tmp_path: Path) -> None:
    """The same outcome when the text is a file on disk, read by ``load``."""
    path = tmp_path / "needs.json"
    path.write_text(case["json"], encoding="utf-8")
    checks = _Checks()
    _document(case, path, checks)
    assert checks.keys == _compared(case)


def test_every_layer_runs_every_case() -> None:
    """Every case of every layer is RUN, in one pass, whatever the parametrised tests
    report. A layer runner that skips a case (``pytest.skip``) fails here; so does one
    whose run COUNTED no comparison, or did not compare every expectation the case states
    (and those its layer always compares); and so does a layer or a case not dispatched.
    The count is made by the comparisons themselves (:class:`_Checks`), never declared
    by the runner. A runner that compares the WRONG values (itself, or a projection) is
    caught by no count: the self-test below feeds each comparison wrong expectations."""
    ran: Counter[str] = Counter()
    for case in CASES:
        try:
            checks = _run(case)
        except pytest.skip.Exception as skipped:
            pytest.fail(
                f"{case['name']}: the {case['layer']} runner skipped: {skipped}"
            )
        assert checks.count > 0, (
            f"{case['name']}: the {case['layer']} runner compared nothing"
        )
        assert checks.keys == _compared(case), case["name"]
        ran[case["layer"]] += 1
    assert dict(ran) == EXPECTED_LAYER_COUNTS
    assert all(ran[layer] > 0 for layer in CASE_KEYS)


def _read_records(case: dict[str, Any]) -> dict[str, Any]:
    """A ``document`` case's records as the reader reads them, by key."""
    return {
        record.key: record for record in _read_version(case, case["json"]).records()
    }


#: For each expectation the corpus states, of each layer, a WRONG value of it for a case
#: that states it: exactly those, so that a case stating an expectation no case stated
#: before needs its row here.
WRONG: dict[tuple[str, str], Any] = {
    ("document", "error"): lambda case, value: "WRONG",
    ("document", "diagnostics"): lambda case, value: [
        *value,
        {"code": "WRONG", "path": "WRONG"},
    ],
    ("document", "origins"): lambda case, value: '{"WRONG": {}}',
    ("document", "name"): lambda case, value: "WRONG",
    ("document", "keys"): lambda case, value: [*value, "WRONG"],
    ("document", "records"): lambda case, value: {
        key: dict.fromkeys(fields, "WRONG") for key, fields in value.items()
    },
    ("document", "source"): lambda case, value: {
        key: [*hops, {"WRONG": 1}] for key, hops in value.items()
    },
    ("document", "unset"): lambda case, value: {
        key: list(_read_records(case)[key].fields) for key in value
    },
    ("document", "part_order"): lambda case, value: {
        key: [*ids, "WRONG"] for key, ids in value.items()
    },
    ("document", "nulls"): lambda case, value: {
        key: [*names, "WRONG"] for key, names in value.items()
    },
    ("git-config", "url"): lambda case, value: "https://wrong.example.org/x.git",
    ("git-config", "remote"): lambda case, value: {
        "host": "wrong.example.org",
        "path": "x",
    },
    ("git-config", "dropped"): lambda case, value: (
        "insteadOf" if value == "include" else "include"
    ),
    ("git-config", "worktree"): lambda case, value: value + "/WRONG",
    ("git-config", "refused"): lambda case, value: not value,
    ("entry", "entry"): lambda case, value: '{"WRONG": 1}',
    ("entry", "findings"): lambda case, value: [*value, ["WRONG", "WRONG"]],
    ("decision", "reads"): lambda case, value: not value,
    ("copy", "origins"): lambda case, value: '{"WRONG": {}}',
    ("copy", "hops"): lambda case, value: {**value, "WRONG": []},
    ("root", "hops"): lambda case, value: [*value, {"root": "WRONG"}],
    ("root", "entry"): lambda case, value: '{"WRONG": 1}',
    ("root", "findings"): lambda case, value: [*value, ["WRONG", "WRONG"]],
}

#: Each (layer, expectation) the corpus states, with the first case stating it non-empty.
STATED = {
    (case["layer"], key): case
    for case in reversed(CASES)
    for key, value in case["expect"].items()
    if value or value is False
}


def _other(leaf: Any) -> Any:
    """A different scalar of the same JSON type as ``leaf``."""
    if isinstance(leaf, bool):
        return not leaf
    if isinstance(leaf, int | float):
        return leaf + 1
    if isinstance(leaf, str):
        return leaf + "~WRONG"
    return "WRONG"


def _last_leaf_changed(value: Any) -> Any:
    """``value`` with its LAST scalar (last key or item at every depth that holds one)
    changed by :func:`_other`, everything else as it is; ``None`` when it holds none."""
    if isinstance(value, dict):
        for key in reversed(list(value)):
            changed = _last_leaf_changed(value[key])
            if changed is not None:
                return {**value, key: changed}
        return None
    if isinstance(value, list):
        for index in reversed(range(len(value))):
            changed = _last_leaf_changed(value[index])
            if changed is not None:
                return [*value[:index], changed, *value[index + 1 :]]
        return None
    return _other(value)


def _json_leaf(value: str) -> str | None:
    """A JSON text with its last scalar changed (an origins table: a leaf of its last
    entry, under a key a projection to the table's keys does not see)."""
    changed = _last_leaf_changed(json.loads(value))
    return None if changed is None else json.dumps(changed)


def _first_list_item_changed(value: dict[str, list[Any]]) -> dict[str, Any] | None:
    """The first non-empty list of ``value`` with its first item's last scalar changed
    (a hop's origin, a finding's key, a hop's last field)."""
    for key, items in value.items():
        if items and (changed := _last_leaf_changed(items[0])) is not None:
            return {**value, key: [changed, *items[1:]]}
    return None


def _swapped(items: list[Any]) -> list[Any] | None:
    """The first two items swapped, when they differ."""
    if len(items) < 2 or items[0] == items[1]:
        return None
    return [items[1], items[0], *items[2:]]


def _first_hop_changed(value: list[dict[str, str]]) -> list[dict[str, str]] | None:
    """The first written hop with its last field (its path) changed."""
    if not value or (changed := _last_leaf_changed(value[0])) is None:
        return None
    return [changed, *value[1:]]


def _part_order_swapped(value: dict[str, list[str]]) -> dict[str, list[str]] | None:
    """The first record's part ids that can be swapped, swapped."""
    for key, ids in value.items():
        if (swapped := _swapped(ids)) is not None:
            return {**value, key: swapped}
    return None


def _entry_commit(value: str) -> str | None:
    """An entry whose first repository's ``commit`` is another sha: a leaf outside
    ``project``."""
    entry = json.loads(value)
    for repository in entry.get("repositories", {}).values():
        commit = repository["git"]["commit"]
        repository["git"]["commit"] = ("0" if commit[0] != "0" else "1") + commit[1:]
        return json.dumps(entry)
    return None


#: For each expectation whose :data:`WRONG` value changes its STRUCTURE (adds an item or
#: a key, or replaces the whole value), a SECOND wrong value that keeps the structure
#: and changes one leaf (or swaps two items, where the order is compared), or ``None``
#: for a case it cannot change so. A runner that compares a PROJECTION of the two values
#: (their keys, their lengths, one part of them) passes the first and fails this one.
WRONG_LEAF: dict[tuple[str, str], Any] = {
    ("document", "diagnostics"): lambda value: (
        [{**value[0], "path": value[0]["path"] + "~WRONG"}, *value[1:]]
        if value
        else None
    ),
    ("document", "origins"): _json_leaf,
    ("document", "keys"): _swapped,
    ("document", "source"): _first_list_item_changed,
    ("document", "part_order"): _part_order_swapped,
    ("entry", "entry"): _entry_commit,
    ("entry", "findings"): lambda value: (
        [[value[0][0], value[0][1] + "~WRONG"], *value[1:]] if value else None
    ),
    ("copy", "origins"): _json_leaf,
    ("copy", "hops"): _first_list_item_changed,
    ("root", "hops"): _first_hop_changed,
    ("root", "entry"): _entry_commit,
    ("root", "findings"): lambda value: (
        [[value[0][0], value[0][1] + "~WRONG"], *value[1:]] if value else None
    ),
}

#: Each row of :data:`WRONG_LEAF` with the first case (of its layer, stating it) that
#: it can change.
LEAF_STATED = {
    (layer, key): next(
        case
        for case in CASES
        if case["layer"] == layer
        and key in case["expect"]
        and leaf(case["expect"][key]) is not None
    )
    for (layer, key), leaf in WRONG_LEAF.items()
}


def _shape(value: Any) -> Any:
    """A value's structure: its keys in order, its lengths, the JSON type of each
    scalar."""
    if isinstance(value, dict):
        return {key: _shape(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_shape(item) for item in value]
    return type(value).__name__


def _expectation_shape(key: str, value: Any) -> Any:
    """An expectation's structure; one stated as JSON text (``origins``, ``entry``)
    read first."""
    return _shape(json.loads(value) if key in {"origins", "entry"} else value)


def test_every_stated_expectation_has_a_wrong_value() -> None:
    assert set(WRONG) == set(STATED)
    assert set(WRONG_LEAF) <= set(WRONG)


#: Every self-test row: (layer, expectation, which wrong value).
SELF_TESTS = sorted(
    [(*expectation, "structure") for expectation in WRONG]
    + [(*expectation, "leaf") for expectation in WRONG_LEAF]
)


@pytest.mark.parametrize("row", SELF_TESTS, ids="/".join)
def test_each_comparison_fails_on_a_wrong_expectation(
    row: tuple[str, str, str],
) -> None:
    """The self-test of the counted comparisons: a case whose one expectation is made
    WRONG fails, through the runner's own comparison, on THAT expectation (a runner
    that compares a value with itself, or reads it from the expectation, passes it).
    Each expectation is made wrong by a value of another structure and, where that is
    what :data:`WRONG` does, ALSO by a value of the same structure with one leaf changed
    (:data:`WRONG_LEAF`), so that a runner comparing a projection of the two values (keys,
    lengths, one part) is red too. Run with the right value first, so that it is the
    wrong value that fails."""
    layer, key, which = row
    if which == "structure":
        case = STATED[(layer, key)]
        made = WRONG[(layer, key)](case, case["expect"][key])
    else:
        case = LEAF_STATED[(layer, key)]
        made = WRONG_LEAF[(layer, key)](case["expect"][key])
        assert _expectation_shape(key, made) == _expectation_shape(
            key, case["expect"][key]
        )
    _run(case)
    wrong = copy.deepcopy(case)
    wrong["expect"][key] = made
    assert wrong["expect"][key] != case["expect"][key]
    with pytest.raises(_Mismatch) as info:
        _run(wrong)
    assert info.value.key == key, str(info.value)


def test_the_order_of_a_finished_entry_is_compared() -> None:
    """Rule 24: the keys of the own entry's ``repositories`` and ``roots`` have one order,
    so a ``root`` case whose expected entry is the same value with either's keys in
    another order fails on ``entry``."""
    (case,) = [
        c
        for c in CASES
        if c["name"] == "two-trees-of-two-names-are-written-in-code-point-order"
    ]
    _run(case)
    for name in ("repositories", "roots"):
        entry = json.loads(case["expect"]["entry"])
        reordered = {**entry, name: dict(reversed(entry[name].items()))}
        assert reordered == entry
        wrong = copy.deepcopy(case)
        wrong["expect"]["entry"] = json.dumps(reordered)
        with pytest.raises(_Mismatch) as info:
            _run(wrong)
        assert info.value.key == "entry"


def test_the_order_of_the_hops_changes_nothing() -> None:
    """Rule 31 is taken over the hops of a file as a set: over every ``root`` case, its
    hops in every rotation, forward and backward, give each hop the same root and path,
    and the same entry and findings."""
    moved = 0
    for case in CASES:
        if case["layer"] != "root":
            continue
        entry = json.loads(case["entry"]) if "entry" in case else None
        given = case["hops"]
        expected, finished, findings = _origins.root_hops(entry, case["reads"], given)
        indices = list(range(len(given)))
        for start in indices:
            turned = indices[start:] + indices[:start]
            for order in (turned, turned[::-1]):
                hops, again, found = _origins.root_hops(
                    entry, case["reads"], [given[index] for index in order]
                )
                assert hops == [expected[index] for index in order], case["name"]
                assert _ordered([again, found]) == _ordered([finished, findings])
                moved += order != indices
    assert moved > 60


# ----------------------------------------------------------------------------- the leak fence


def _authority_leak(origin: str) -> list[str]:
    """What a written origin holding ``://`` may not hold (rule 10)."""
    scheme, rest = origin.split("://", 1)
    problems = []
    if scheme.lower() == "file":
        problems.append("a file: URL")
    if "?" in rest or "#" in rest:
        problems.append("a query or fragment")
    authority = rest.split("/", 1)[0]
    if "@" in authority:
        problems.append("userinfo")
    _, colon, port = authority.partition(":")
    if colon and not port.isdigit() and port != "":
        problems.append("an authority ':' that is no port")
    return problems


def test_no_written_origin_leaks() -> None:
    """Over every ``copy`` case's output: a written origin holding ``://`` has no
    userinfo, query, fragment, non-digit port and is no ``file:`` URL; one written for a
    URL label of another scheme without ``://`` (rule 10's fallback) holds no ``?``,
    ``#``, ``@`` or ``:``; one written for a ``file:`` label is relative; and the same
    of every table key."""
    checked = fallbacks = 0
    for case in CASES:
        if case["layer"] != "copy":
            continue
        table, hops = copy_run(case)
        own_key = case["writer"].get("key")
        written = [origin for keys in hops.values() for origin in keys]
        written += [key for key in table or {} if key != own_key]
        for origin in written:
            checked += 1
            where = f"{case['name']}: {origin!r}"
            if "://" in origin:
                assert _authority_leak(origin) == [], where
            else:
                assert not origin.startswith("/"), where
                assert not origin.lower().startswith("file:"), where
        # the hops filled with a URL label of a scheme other than file (an unnamed
        # file read from a URL): written as a URL, or as rule 10's fallback segment
        for read in case.get("reads", []):
            label = read["label"]
            if "://" not in label or label.split("://", 1)[0].lower() == "file":
                continue
            document = json.loads(read["document"])
            by_id = {need["id"]: need for need in document["needs"]}
            for record_id in read["write"]:
                stated = ["origin" in hop for hop in by_id[record_id]["source"]]
                for is_stated, origin in zip(
                    stated, hops.get(read["prefix"] + record_id, []), strict=True
                ):
                    if is_stated or "://" in origin:
                        continue
                    fallbacks += 1
                    assert not set(origin) & set("?#@:"), f"{case['name']}: {origin!r}"
    assert checked > 40
    assert fallbacks >= 4
