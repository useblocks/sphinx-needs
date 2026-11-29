"""Declarative marker-extraction tests.

Each case in ``tests/data/extraction/*.yaml`` supplies an input (``lang`` +
``config`` + ``source``); the extractor is run on it and its output is compared
to two committed JSON snapshots. See ``tests/data/extraction/README.md``.

The cases of ``doxygen_mint.yaml`` (``extract: [doxygen_mint]``) are the Doxygen plan's
instead: a case's ``files`` are analysed together as a project's universe, and the plan
made of their records is compared to one committed snapshot (:func:`_mint`).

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
from sphinx_codelinks.analyse.doxygen_plan import plan, universe_files
from sphinx_codelinks.analyse.utils import init_tree_sitter
from sphinx_codelinks.config import (
    DoxygenNeedsConfig,
    MultilineNeedsConfig,
    NeedIdRefsConfig,
    OneLineCommentStyle,
    PreprocessorConfig,
    SourceAnalyseConfig,
    convert_doxygen_needs_config,
)
from sphinx_codelinks.source_discover.config import CommentType

FIXTURE_DIR = Path(__file__).parent / "data" / "extraction"

# fixture ``lang`` -> (comment type, source-file extension)
LANG_MAP: dict[str, tuple[CommentType, str]] = {
    "cpp": (CommentType.cpp, "cpp"),
    "c": (CommentType.cpp, "c"),
    # A C/C++ header (.h): libclang infers C from the extension, so the engine
    # must pin the language to the -std or -std=c++17 yields a NULL TU.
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


MINT = "doxygen_mint"
"""The ``extract`` entry of a Doxygen plan case."""


def _is_mint(case: dict) -> bool:
    return MINT in case.get("extract", ())


def _all_cases() -> list:
    cases = []
    for path in sorted(FIXTURE_DIR.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for name, case in data.items():
            cases.append(pytest.param(case, id=f"{path.stem}-{name}"))
    return cases


def _load_cases() -> list:
    """The extraction cases: every case but the Doxygen plan's."""
    return [param for param in _all_cases() if not _is_mint(param.values[0])]


def _load_mint_cases() -> list:
    """The Doxygen plan's cases (``extract: [doxygen_mint]``)."""
    return [param for param in _all_cases() if _is_mint(param.values[0])]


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


def _build_doxygen_config(config) -> DoxygenNeedsConfig:
    """The ``doxygen_needs`` table of a case, written as ``ubproject.toml`` writes it
    (only its ``trace_commands`` matter to the extraction); the table's defaults, which
    configure no trace command, when the case gives none."""
    if not isinstance(config, dict) or "doxygen_needs" not in config:
        return DoxygenNeedsConfig()
    return convert_doxygen_needs_config(config["doxygen_needs"])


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

    # Which extractors to run. Defaults to the first three; a fixture narrows this
    # (e.g. a need-refs case sets ``extract: [need_refs]``) so unrelated markers — like
    # ``@need-ids:`` matching the ``@`` one-line start — don't add noise. The Doxygen
    # pass (``get_doxygen_needs``) runs only when a case lists ``doxygen``; a reference
    # marker then leaves a block's body only when ``need_refs`` is listed too.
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
        get_doxygen_needs="doxygen" in extract,
        oneline_comment_style=style,
        multiline_needs_config=_build_multiline_config(config),
        doxygen_needs_config=_build_doxygen_config(config),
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


# The Doxygen plan's cases. A case has no ``source``: each entry of its ``files`` (a path
# relative to ``src_dir`` mapped to the file's text, written as exact bytes) is a file
# of the project's universe, and every one of them is analysed, together, with the
# Doxygen pass on and every other extractor off, by the tree-sitter engine, in the
# case's ``lang`` (its comment type: ``cpp`` for C and C++ files whatever their
# extension). ``config.doxygen_needs`` is the table as ``ubproject.toml`` writes it, and
# ``config.needs_types`` maps each declared need type to its prefix. The snapshot is the
# plan made of the records: ``{"needs": [...], "findings": [...]}``
# (``Plan.to_dict``). The universe is analysed and planned a second time with its files
# in the reverse order, and the plan must be the same: discovery order changes nothing.


def _mint(case: dict, root: Path, *, reverse: bool = False) -> dict:
    """The plan of a Doxygen plan case's universe, written under ``root``."""
    comment_type, _ = LANG_MAP[case["lang"]]
    config = case.get("config") or {}
    table = convert_doxygen_needs_config(config["doxygen_needs"])
    paths = []
    for relative, text in case["files"].items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_exact(path, text)
        paths.append(path)
    cfg = SourceAnalyseConfig(
        src_files=sorted(paths, reverse=reverse),
        src_dir=root,
        comment_type=comment_type,
        get_oneline_needs=False,
        get_need_id_refs=False,
        get_multiline_needs=False,
        get_doxygen_needs=True,
        doxygen_needs_config=table,
    )
    analyse = SourceAnalyse(cfg)
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run(log_summary=False)
    universe = universe_files(analyse.doxygen_blocks, analyse.definitions, root, paths)
    if reverse:
        universe.reverse()
    return plan(
        universe,
        table,
        config.get("needs_types", {}),
        config.get("needs_fields", {}),
    ).to_dict()


@pytest.mark.parametrize("case", _load_mint_cases())
def test_doxygen_mint_fixture(case: dict, tmp_path: Path, snapshot_extraction) -> None:
    """The plan of the case's universe is its snapshot, whatever order its files are
    discovered in."""
    forward, backward = tmp_path / "forward", tmp_path / "backward"
    forward.mkdir()
    backward.mkdir()
    planned = _mint(case, forward)
    assert _mint(case, backward, reverse=True) == planned
    assert snapshot_extraction == planned


def test_the_plan_cases_are_in_their_own_file() -> None:
    """Every case of ``doxygen_mint.yaml`` is a plan case, with ``files`` and no
    ``source``, and no other file holds one: the two harness paths cannot swap a case."""
    for param in _all_cases():
        case = param.values[0]
        in_mint_file = str(param.id).startswith(f"{MINT}-")
        assert _is_mint(case) == in_mint_file, param.id
        if in_mint_file:
            assert case["extract"] == [MINT], param.id
            assert "source" not in case, param.id
            assert case["files"], param.id
