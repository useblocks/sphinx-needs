"""Declarative marker-extraction tests.

Each case in ``tests/data/extraction/*.yaml`` supplies an input (``lang`` +
``config`` + ``source``); the extractor is run on it and its output is compared
to two committed JSON snapshots. See ``tests/data/extraction/README.md``.

The YAML files ubCode's ``sync_codelinks_expected.py`` names in
``SHARED_FIXTURES`` are copied byte for byte
into ubCode, which takes their snapshots as the expected output of its parity
test: a change to such a case or snapshot is a contract change, which the
ubCode side re-syncs.
"""

import json
from pathlib import Path

import pytest
import yaml

from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.utils import init_tree_sitter
from sphinx_codelinks.config import (
    MultilineNeedsConfig,
    NeedIdRefsConfig,
    OneLineCommentStyle,
    PreprocessorConfig,
    SourceAnalyseConfig,
)
from sphinx_codelinks.source_discover.config import CommentType

FIXTURE_DIR = Path(__file__).parent / "data" / "extraction"

# fixture ``lang`` -> (comment type, source-file extension)
LANG_MAP: dict[str, tuple[CommentType, str]] = {
    "cpp": (CommentType.cpp, "cpp"),
    "c": (CommentType.cpp, "c"),
    # A C/C++ header (.h): libclang infers C from the extension, so the engine
    # pins the language with -x (C++ unless `header_language` is "c"), or
    # -std=c++17 yields a NULL TU.
    "cpp_header": (CommentType.cpp, "h"),
    "python": (CommentType.python, "py"),
    "csharp": (CommentType.cs, "cs"),
    "rust": (CommentType.rust, "rs"),
    "yaml": (CommentType.yaml, "yaml"),
    "go": (CommentType.go, "go"),
    "jsonc": (CommentType.jsonc, "jsonc"),
    "bash": (CommentType.bash, "sh"),
    "powershell": (CommentType.powershell, "ps1"),
    # The suffix picks the grammar (utils.ts_grammar_key): TypeScript for .ts, TSX
    # for .tsx and the JavaScript family, so each key pins the grammar it runs.
    "typescript": (CommentType.ts, "ts"),
    "tsx": (CommentType.ts, "tsx"),
    "js": (CommentType.ts, "js"),
    "vhdl": (CommentType.vhdl, "vhd"),
    "swift": (CommentType.swift, "swift"),
}


def _load_cases() -> list:
    cases = []
    for path in sorted(FIXTURE_DIR.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for name, case in data.items():
            cases.append(pytest.param(case, id=f"{path.stem}-{name}"))
    return cases


def _build_oneline_style(config) -> OneLineCommentStyle:
    if config in (None, "default"):
        return OneLineCommentStyle()
    kwargs = {
        key: config[key]
        for key in ("start_sequence", "end_sequence", "field_split_char")
        if key in config
    }
    if "needs_fields" in config:
        kwargs["needs_fields"] = config["needs_fields"]
    return OneLineCommentStyle(**kwargs)


def _build_multiline_config(config) -> MultilineNeedsConfig:
    if not isinstance(config, dict) or "multiline_needs" not in config:
        return MultilineNeedsConfig()
    return MultilineNeedsConfig(**config["multiline_needs"])


# Snapshot contract (the README has the detail). The marked content is
# ``SourceAnalyse.dump_marked_content``'s payload: the ``to_dict()`` of each
# ``all_marked_content`` entry, in production's order (``_build_marked_content``).
# The warnings are a second snapshot, of ``analyse.warnings``' records
# (``_build_warnings``). Deviations from production output: paths relative to
# ``tmp_path``, one additive ``tagged_scope_type`` key per entry, and the
# warnings sorted. Nothing else is added, renamed, wrapped or exploded.


def _write_exact(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` with exactly the bytes it contains.

    ``Path.write_text`` opens the file in text mode (``newline=None``), which
    makes Python translate every ``\\n`` to ``os.linesep`` on write. Writing
    through ``write_bytes`` bypasses that, so the file on disk holds the
    case's bytes as they are, on every platform.
    """
    path.write_bytes(text.encode("utf-8"))


def _relative_filepath(filepath: Path, root: Path) -> str:
    """Snapshot a filepath relative to the test root (``tmp_path``).

    Production emits an absolute path; ``tmp_path`` is unique per test run and
    per machine, so a plain ``str()`` would make the snapshot non-deterministic.
    Relative-to-root (rather than ``.name``) keeps the value meaningful even if
    a future fixture nests its source file under a subdirectory of ``tmp_path``.

    The result is always forward-slash separated (``Path.as_posix()``), even
    on Windows, so a snapshot can never acquire a backslash path separator —
    every existing snapshot uses ``/`` and a mixed separator would make the
    same case snapshot differently per platform.
    """
    return filepath.relative_to(root).as_posix()


def _build_marked_content(analyse: SourceAnalyse, tmp_path: Path) -> list[dict]:
    """Reproduce ``SourceAnalyse.dump_marked_content``'s payload verbatim.

    Consumes ``analyse.all_marked_content`` — the exact list production dumps,
    already sorted by ``(filepath, source_map.start.row,
    source_map.start.column, kind)`` — and calls each entry's own
    ``to_dict()``, so both the shape and the ordering come from production
    itself rather than being re-derived from ``oneline_needs`` /
    ``need_id_refs`` / ``multiline_needs`` separately.

    Entries starting at the same position are possible only with overlapping
    markers (not refused today); they are listed references first, then
    one-line needs, then multi-line needs. Two references never start at one
    position: the marker matches of a line do not overlap, and the references of
    one line are listed left to right.
    """
    items = []
    for entry in analyse.all_marked_content:
        scope_type = entry.tagged_scope.type if entry.tagged_scope is not None else None
        item = entry.to_dict()
        item["filepath"] = _relative_filepath(entry.filepath, tmp_path)
        # Additive, test-only field — see the snapshot contract above. Not
        # part of production's Metadata.to_dict().
        item["tagged_scope_type"] = scope_type
        items.append(item)
    return items


def _build_warnings(analyse: SourceAnalyse, tmp_path: Path) -> list[dict]:
    """Reproduce the warnings production reports for this case.

    ``analyse.warnings`` is the list the ``src-trace`` directive
    reports from and ``codelinks analyse`` prints: each ``AnalyseWarning`` is
    snapshotted as its ``__dict__``, with ``file_path`` made relative to
    ``tmp_path``.

    The one deviation from production: the records are sorted. Production
    reports them in the order the tree-sitter query captures arrive, which
    is not position-sorted and differs between two runs of the same input
    once more than one extractor is on, so no snapshot could pin it.
    """
    records = []
    for warning in analyse.warnings:
        record = dict(warning.__dict__)
        record["file_path"] = _relative_filepath(Path(record["file_path"]), tmp_path)
        records.append(record)
    records.sort(
        key=lambda r: (r["file_path"], r["lineno"], r["type"], r["sub_type"], r["msg"])
    )
    return records


def _build_preprocessor(case: dict, tmp_path: Path) -> PreprocessorConfig:
    """Build the libclang ``PreprocessorConfig`` for a case.

    ``compile_commands`` (a list of ``{file, arguments}`` entries, each with an
    optional ``directory`` relative to ``tmp_path``, ``tmp_path`` itself by default)
    is materialized into a real ``compile_commands.json`` under ``tmp_path``, with
    each ``directory`` created (a build's directory exists) and written absolute, so
    the engine resolves per-file flags from it. ``compile_commands_raw`` instead writes a verbatim
    string as the DB (to exercise a present-but-malformed DB).
    ``compile_commands_path`` instead points at an explicit path (which may be
    intentionally absent, to exercise the fallback). Otherwise only the global
    ``defines`` apply. ``target`` is the ``[preprocessor] target`` setting, which
    the engine reads where the build names no target (see ``analyse/preproc/target.py``).
    ``sysroot`` is the ``[preprocessor] sysroot`` setting, a path relative to
    ``tmp_path`` (the case's directory, as the setting resolves against the
    configuration file's), given to a cross target's parse (see
    ``analyse/preproc/sysroot.py``). ``std``, ``c_std`` and ``header_language`` are
    the ``[preprocessor]`` settings of those names, which decide the language and the
    standard a file outside every compilation-database entry is read in (see
    ``compile_db.standalone_language``); an absent one keeps its default.
    """
    defines = case.get("defines", [])
    compile_commands: Path | None = None
    if "compile_commands" in case:
        db = tmp_path / "compile_commands.json"
        for e in case["compile_commands"]:
            (tmp_path / e.get("directory", ".")).mkdir(parents=True, exist_ok=True)
        entries = [
            {
                "directory": str(tmp_path / e["directory"])
                if "directory" in e
                else str(tmp_path),
                "file": e["file"],
                "arguments": e["arguments"],
            }
            for e in case["compile_commands"]
        ]
        _write_exact(db, json.dumps(entries))
        compile_commands = db
    elif "compile_commands_raw" in case:
        db = tmp_path / "compile_commands.json"
        _write_exact(db, case["compile_commands_raw"])
        compile_commands = db
    elif "compile_commands_path" in case:
        compile_commands = tmp_path / case["compile_commands_path"]
    return PreprocessorConfig(
        defines=defines,
        compile_commands=compile_commands,
        std=case.get("std", "c++17"),
        target=case.get("target"),
        sysroot=(tmp_path / case["sysroot"]).resolve() if "sysroot" in case else None,
        **{key: case[key] for key in ("c_std", "header_language") if key in case},
    )


# A case's ``source`` is written with LF line endings unless the case sets
# ``line_endings`` to ``crlf`` or ``cr``; every ``\n`` is then replaced by that
# ending before the file is written. Such a case is also run a second time
# with LF endings, and the two outputs must be equal: line endings never change
# what is extracted, or where.
LINE_ENDINGS = {"lf": "\n", "crlf": "\r\n", "cr": "\r"}


def _extract(case: dict, root: Path, source: str) -> tuple[list[dict], list[dict]]:
    """Run one case's ``source`` through ``SourceAnalyse`` under ``root``.

    Returns the normalized (marked content, warnings) pair.
    """
    comment_type, ext = LANG_MAP[case["lang"]]
    config = case.get("config")
    style = _build_oneline_style(config)

    markers = config.get("need_id_markers") if isinstance(config, dict) else None
    refs_config = NeedIdRefsConfig(markers=markers) if markers else NeedIdRefsConfig()

    # Which extractors to run. Defaults to all; a fixture narrows this (e.g. a
    # need-refs case sets ``extract: [need_refs]``) so unrelated markers — like
    # ``@need-ids:`` matching the ``@`` one-line start — don't add noise.
    extract = case.get("extract", ["oneline", "need_refs", "multiline"])

    # Engine selection. The default tree-sitter path sees every comment; the
    # libclang path evaluates the preprocessor (``defines``) and excludes markers
    # in inactive #if/#ifdef branches. libclang needs the clang bindings.
    engine = case.get("engine", "treesitter")
    preprocessor = None
    if engine == "libclang":
        pytest.importorskip("clang.cindex")
        preprocessor = _build_preprocessor(case, root)

    src_path = root / f"case.{ext}"
    _write_exact(src_path, source)
    # Further files the case needs on disk (a database entry's main file that
    # includes the source, a header), written as exact bytes; never analysed.
    for relative, text in case.get("files", {}).items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_exact(path, text)

    cfg = SourceAnalyseConfig(
        src_files=[src_path],
        src_dir=root,
        comment_type=comment_type,
        get_oneline_needs="oneline" in extract,
        get_need_id_refs="need_refs" in extract,
        get_multiline_needs="multiline" in extract,
        oneline_comment_style=style,
        multiline_needs_config=_build_multiline_config(config),
        need_id_refs_config=refs_config,
        preprocessor=preprocessor,
    )
    analyse = SourceAnalyse(cfg)
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    return _build_marked_content(analyse, root), _build_warnings(analyse, root)


@pytest.mark.parametrize("case", _load_cases())
def test_extraction_fixture(case: dict, tmp_path: Path, snapshot_extraction) -> None:
    line_endings = case.get("line_endings", "lf")
    source = case["source"].replace("\n", LINE_ENDINGS[line_endings])
    content, warnings = _extract(case, tmp_path, source)

    if line_endings != "lf":
        lf_root = tmp_path / "lf"
        lf_root.mkdir()
        assert (content, warnings) == _extract(case, lf_root, case["source"])

    # Two independent snapshots per case, mirroring the two independent outputs
    # production produces (see the snapshot contract above):
    # marked content under the default (unnamed) snapshot, warnings under a
    # separately named one.
    assert snapshot_extraction == content
    assert snapshot_extraction(name="warnings") == warnings


def _csharp_cases() -> list:
    return [param for param in _load_cases() if param.values[0]["lang"] == "csharp"]


@pytest.mark.parametrize("case", _csharp_cases())
def test_the_csharp_alias_extracts_the_same_records(
    case: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``comment_type = "csharp"`` is ``cs``: every C# case gives the same records and
    warnings under both, so the snapshots above hold for either spelling."""
    expected = _extract(case, tmp_path, case["source"])
    assert any(expected)
    monkeypatch.setitem(LANG_MAP, "csharp", ("csharp", "cs"))
    assert _extract(case, tmp_path, case["source"]) == expected


def _swift_cases() -> list:
    return [param for param in _load_cases() if param.values[0]["lang"] == "swift"]


@pytest.mark.parametrize("case", _swift_cases())
def test_a_swift_case_parses_without_an_error(case: dict) -> None:
    """Every Swift case is valid Swift as tree-sitter-swift reads it: no ``ERROR`` or
    ``MISSING`` node. tree-sitter cores recover from a syntax error differently (0.25 and
    0.27 do, for Swift's block comments), so a case that needed recovery would pin one
    core's recovery rather than the extraction."""
    parser, _ = init_tree_sitter(CommentType.swift)
    tree = parser.parse(case["source"].encode("utf-8"))
    assert not tree.root_node.has_error


#: How many Swift cases each shared file holds: the guard above runs over every one of
#: them, and a case added or moved updates this table.
SWIFT_CASES_PER_FILE = {
    "entities": 11,
    "extra_languages": 1,
    "line_endings": 1,
    "multiline_needs": 2,
    "need_refs": 1,
    "oneline": 15,
    "positions": 2,
    "scope": 7,
}


def test_the_swift_cases_are_the_ones_listed() -> None:
    """The guard above runs over exactly the Swift cases of each file."""
    counts: dict[str, int] = {}
    for param in _swift_cases():
        stem = str(param.id).split("-", 1)[0]
        counts[stem] = counts.get(stem, 0) + 1
    assert counts == SWIFT_CASES_PER_FILE
