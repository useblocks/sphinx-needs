"""The draft "2a3" (UNRELEASED), held to its conformance corpus, every layer of it.

``tests/fixtures/needs_json_2a3_draft_conformance.toml`` is the executable half of
``design/v2a3-draft.md``, in four layers: ``document`` (the reader: the table, and the
"2a2" cases carried over), ``git-config`` (rules 16 and 6), ``entry`` (rules 14 and 17,
and 6 on its ``origin_url``; rule 15 is pinned per tool, by sphinx-needs'
``test_git_files.py``) and ``copy`` (rules 10, 13 and 20 to 24). The draft is reached
through the private switch only (``reader._UNRELEASED_DRAFTS`` added to
``reader._DRAFTS``), and its rules are the private ``ub_needs_exchange._origins``.

Asserted: every case's outcome; the number of cases, and of each layer's, so that a trimmed
corpus is red; that every layer RAN every case, each layer's runner returning the number of
comparisons it made (a runner that skips a case, or compares nothing, is red); and,
over every ``copy`` case's output, that no written origin holds userinfo, a query, a
fragment, a ``file:`` URL, an absolute path or a credential (the contract's leak fence).
Values whose key order a rule fixes are read from their JSON text and compared in order.
The "2a2" runner (``test_draft_conformance.py``) and its corpus are not touched.
"""

from __future__ import annotations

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
EXPECTED_LAYER_COUNTS = {"document": 101, "git-config": 85, "entry": 30, "copy": 42}

CASE_KEYS = {
    "document": {"name", "why", "layer", "json", "options", "expect"},
    "git-config": {"name", "why", "layer", "config", "config_bytes", "expect"},
    "entry": {"name", "why", "layer", "read", "told", "expect"},
    "copy": {"name", "why", "layer", "own", "writer", "reads", "options", "expect"},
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
    "git-config": {"url", "remote"},
    "entry": {"entry", "findings"},
    "copy": {"origins", "hops"},
}
READ_KEYS = {"commit", "branch", "origin_url", "shallow", "repo_path"}
WRITER_KEYS = {"key", "entry", "srcdir"}
READS_KEYS = {"label", "prefix", "write", "document"}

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
            # a remote is reduced from a url: none without one
            assert "url" in expect or "remote" not in expect, name
        elif layer == "entry":
            assert set(case.get("read", {})) <= READ_KEYS, name
            assert {"entry", "findings"} == set(expect), name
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


def _document(case: dict[str, Any], text: str | Path) -> int:
    expect = case["expect"]
    options = case.get("options", {})
    requested = options.get("version")
    drafts = options.get("drafts", DEFAULT_DRAFTS)

    def read() -> Version:
        document = load(text) if isinstance(text, Path) else parse(text)
        return document.select_version(requested, drafts=drafts)

    if "error" in expect:
        with pytest.raises(ExchangeError) as info:
            read()
        assert info.value.code == expect["error"]
        return 1

    version = read()
    records = version.records()
    by_key = {record.key: record for record in records}
    found = [*version.diagnostics, *(d for r in records for d in r.diagnostics)]
    assert Counter((d.code, d.path) for d in found) == Counter(
        (d["code"], d["path"]) for d in expect["diagnostics"]
    )
    if "origins" in expect:
        assert _ordered(dict(version._origins)) == _ordered(
            json.loads(expect["origins"])
        )
    if "name" in expect:
        assert version.name == expect["name"]
    if "keys" in expect:
        assert [record.key for record in records] == expect["keys"]
    for key, fields in expect.get("records", {}).items():
        assert key in by_key, f"no record {key!r} was read"
        assert set(fields) <= set(by_key[key].fields)
        assert _as_json(
            {name: by_key[key].fields[name] for name in fields}
        ) == _as_json(fields)
    for key, hops in expect.get("source", {}).items():
        assert key in by_key, f"no record {key!r} was read"
        assert _as_json(list(by_key[key].source)) == _as_json(hops)
    for key in expect.get("absent", []):
        assert key not in by_key, f"{key!r} was read as a record"
    for key, names in expect.get("unset", {}).items():
        assert key in by_key, f"no record {key!r} was read"
        assert sorted(set(names) & set(by_key[key].fields)) == []
    for key, ids in expect.get("part_order", {}).items():
        assert key in by_key, f"no record {key!r} was read"
        assert list(by_key[key].fields["parts"]) == ids
    for key, names in expect.get("nulls", {}).items():
        assert key in by_key, f"no record {key!r} was read"
        fields = by_key[key].fields
        assert {
            name: name in fields and fields[name] is None for name in names
        } == dict.fromkeys(names, True)
    # the diagnostics, and each expectation the case states
    return 1 + sum(1 for key in expect if key != "diagnostics")


def _config_bytes(case: dict[str, Any]) -> bytes:
    if "config" in case:
        return case["config"].encode("utf-8")
    return case["config_bytes"].encode("latin-1")


def _git_config(case: dict[str, Any]) -> int:
    expect = case["expect"]
    url = _origins.config_remote_url(_config_bytes(case))
    assert url == expect.get("url")
    remote = None if url is None else _origins.reduce_remote(url)
    assert remote == expect.get("remote")
    if remote is not None:
        assert list(remote) == ["host", "path"]
    return 2


def _entry(case: dict[str, Any]) -> int:
    expect = case["expect"]
    entry, findings = _origins.own_entry(
        ENTRY_PROJECT, case.get("read"), case.get("told", {})
    )
    assert _ordered(entry) == _ordered(json.loads(expect["entry"]))
    assert sorted(map(list, findings)) == sorted(expect["findings"])
    return 2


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


def _copy(case: dict[str, Any]) -> int:
    expect = case["expect"]
    table, hops = copy_run(case)
    if "origins" in expect:
        assert table is not None
        assert _ordered(table) == _ordered(json.loads(expect["origins"]))
    else:
        assert table is None
    assert hops == expect["hops"]
    return 2


_RUNNERS = {
    "document": lambda case: _document(case, case["json"]),
    "git-config": _git_config,
    "entry": _entry,
    "copy": _copy,
}


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_case(case: dict[str, Any]) -> None:
    assert _RUNNERS[case["layer"]](case) > 0


@pytest.mark.parametrize(
    "case",
    [case for case in CASES if case["layer"] == "document"],
    ids=[case["name"] for case in CASES if case["layer"] == "document"],
)
def test_document_case_read_from_a_file(case: dict[str, Any], tmp_path: Path) -> None:
    """The same outcome when the text is a file on disk, read by ``load``."""
    path = tmp_path / "needs.json"
    path.write_text(case["json"], encoding="utf-8")
    _document(case, path)


def test_every_layer_runs_every_case() -> None:
    """Every case of every layer is RUN, in one pass, whatever the parametrised tests
    report: a layer runner that skips a case (``pytest.skip``) fails here, one that
    returns without comparing anything (its count of comparisons not above zero) is red,
    and so is a layer or a case not dispatched."""
    ran: Counter[str] = Counter()
    for case in CASES:
        try:
            compared = _RUNNERS[case["layer"]](case)
        except pytest.skip.Exception as skipped:
            pytest.fail(
                f"{case['name']}: the {case['layer']} runner skipped: {skipped}"
            )
        assert isinstance(compared, int) and compared > 0, (
            f"{case['name']}: the {case['layer']} runner compared nothing"
        )
        ran[case["layer"]] += 1
    assert dict(ran) == EXPECTED_LAYER_COUNTS
    assert all(ran[layer] > 0 for layer in CASE_KEYS)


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
