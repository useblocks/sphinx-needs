# @Test the rediscovery of includes a parse could not resolve, TEST_PREPROC_PENDING_1, test, [IMPL_PREPROC_1]
"""A parse made before an included file existed goes stale when the file appears
(useblocks/sphinx-needs#2584).

With the preprocessor-aware engine, a ``#include`` libclang reports as ``'x' file
not found`` leaves no trace in what a build watches: ``SourceAnalyse.dependencies``
holds the compile database, the main files and the files the parse FOUND. So a
parse of a tree indexed before a generated header's first build stays "fresh"
when the header appears, and the code behind it (an ``#ifdef`` arm its macros
decide) stays hidden. These tests pin the places a parse's unresolved includes
are watched: every candidate path the compiler's lookup would have found the name
at, in search order; an ``#include_next``'s directories after the one the
including file was found in; a forced include's working directory first; and the
cap that watches the directories' times instead.
"""

import json
import os
import time
from pathlib import Path

import pytest

pytest.importorskip("clang.cindex")

from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.pending import (
    PENDING_MISSING_DIRECTORY,
    PENDING_UNSETTLED_DIRECTORY,
    PendingKey,
    PendingValue,
    merge_pending,
    pending_directory_key,
    pending_file_key,
    pending_value_holds,
)
from sphinx_codelinks.analyse.preproc import compile_db, libclang_parser
from sphinx_codelinks.analyse.preproc.headers import (
    ClosureMemo,
    UnitRecord,
    lexical_closure,
)
from sphinx_codelinks.analyse.preproc.includer import (
    IncludeDirective,
    SearchPath,
    lookup_directories,
    pending_signature,
)
from sphinx_codelinks.config import PreprocessorConfig, SourceAnalyseConfig
from sphinx_codelinks.sphinx_extension.rediscovery import (
    pending_changed,
    pending_fingerprint,
)

from .test_need_id_refs import _build, _json, _project
from .test_preproc_includer import _db, _run, _touch, _write


def _lookup(
    name: str,
    including: Path,
    path: SearchPath,
    *,
    angled: bool = False,
    next_: bool = False,
) -> list[Path]:
    return lookup_directories(
        IncludeDirective(name, angled, 1, next=next_), including, path
    )


def test_lookup_directories_search_order(tmp_path: Path) -> None:
    """A quoted or angled name: the including file's directory, then ``-iquote``,
    then the include path -- a failed angled lookup is retried as a quoted one,
    so both forms name the same candidates. An ``#include_next`` continues in the
    directories after the one the including file was found in."""
    main = _touch(tmp_path / "src" / "main.cpp")
    path = SearchPath(
        quote=(tmp_path / "q",), angled=(tmp_path / "i1", tmp_path / "i2")
    )
    expected = [main.parent, tmp_path / "q", tmp_path / "i1", tmp_path / "i2"]
    assert _lookup("x.h", main, path) == expected
    assert _lookup("x.h", main, path, angled=True) == expected

    # an ``#include_next`` in a header found on the first ``-I`` directory:
    # only the directories after it
    header = (tmp_path / "i1" / "next.h").resolve()
    _touch(header)
    directive = IncludeDirective("next.h", angled=True, line=1, next=True)
    assert lookup_directories(directive, header, path) == [tmp_path / "i2"]

    # in a file found on no search directory (a unit's main file), the lookup
    # starts from the beginning, as clang does
    assert lookup_directories(directive, main, path) == expected


def test_pending_signature_keeps_directories_past_the_cap(tmp_path: Path) -> None:
    """Up to the cap each candidate path is watched itself (``None``: it held no
    file); past it the directories' times are kept instead, so a file created
    under one is still seen."""
    few = [tmp_path / "d" / f"{n}.h" for n in range(3)]
    signature = pending_signature(few)
    assert signature == {pending_file_key(path): None for path in few}

    exactly = [tmp_path / "d" / f"{n}.h" for n in range(1024)]
    signature = pending_signature(exactly)
    assert signature == {pending_file_key(path): None for path in exactly}

    (tmp_path / "d").mkdir()
    many = [tmp_path / "d" / f"{n}.h" for n in range(1025)]
    signature = pending_signature(many)
    assert signature == {
        pending_directory_key(tmp_path / "d"): (tmp_path / "d").stat().st_mtime_ns
    }


def test_pending_signature_counts_files_not_directories(tmp_path: Path) -> None:
    """A directory named like the include does not count -- the compiler's lookup
    skips it -- so a candidate holding one signs as ``None``, exactly like a
    missing one."""
    (tmp_path / "x.h").mkdir()
    assert pending_signature([tmp_path / "x.h"]) == {
        pending_file_key(tmp_path / "x.h"): None
    }


def test_pending_changed_reports_an_appearing_file_only(tmp_path: Path) -> None:
    """The fingerprint is stale once a candidate path is a FILE: a directory
    appearing at one -- or nothing -- leaves it fresh; a watched directory's
    changed time stales it."""
    fingerprint = pending_fingerprint(
        pending_signature([tmp_path / "a" / "x.h", tmp_path / "b" / "y.h"])
    )
    assert not pending_changed(fingerprint)
    # a directory named like the include does not count
    (tmp_path / "a" / "x.h").mkdir(parents=True)
    assert not pending_changed(fingerprint)
    # a file does
    (tmp_path / "b" / "y.h").parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "b" / "y.h").write_text("#define Y 1\n", encoding="utf-8")
    assert pending_changed(fingerprint)

    (tmp_path / "w").mkdir()
    watched = pending_fingerprint(
        pending_signature([tmp_path / "w" / f"{n}.h" for n in range(1025)])
    )
    assert not pending_changed(watched)
    (tmp_path / "w" / "x.h").write_text("#define X 1\n", encoding="utf-8")
    assert pending_changed(watched)


def test_pending_signature_marks_a_missing_watched_directory(tmp_path: Path) -> None:
    """Past the cap a missing directory is watched where it is, not at an
    ancestor, in an explicit state: it stales the record when the directory appears."""
    many = [tmp_path / "missing" / "gen" / f"{n}.h" for n in range(1025)]
    signature = pending_signature(many)
    assert signature == {
        pending_directory_key(tmp_path / "missing" / "gen"): PENDING_MISSING_DIRECTORY
    }
    fingerprint = pending_fingerprint(signature)
    assert not pending_changed(fingerprint)
    (tmp_path / "missing" / "gen").mkdir(parents=True)
    assert pending_changed(fingerprint)


def test_missing_directory_state_is_fresh_for_a_regular_file(tmp_path: Path) -> None:
    """A regular file occupying the watched path is still no directory: the record
    stays fresh, as the maintainer asked, until a directory appears there."""
    path = tmp_path / "gen"
    path.write_text("not a directory", encoding="utf-8")
    assert pending_value_holds(path, PENDING_MISSING_DIRECTORY)
    path.unlink()
    assert pending_value_holds(path, PENDING_MISSING_DIRECTORY)
    path.mkdir()
    assert not pending_value_holds(path, PENDING_MISSING_DIRECTORY)


def test_merge_pending_keeps_the_less_trusted_past_cap_state(tmp_path: Path) -> None:
    """Two units can serialize the same watched directory past the cap, one with a
    timestamp and one unsettled. The merge keeps the unsettled state in either order,
    so the later write cannot hide the first lookup's race."""
    directory = tmp_path / "inc"
    directory.mkdir()
    candidates = [directory / f"{n}.h" for n in range(1025)]
    old = time.time_ns() - 10_000_000_000
    os.utime(directory, ns=(old, old))
    timestamped = pending_signature(candidates, lookup_started=time.time_ns())
    key = pending_directory_key(directory)
    assert isinstance(timestamped[key], int)
    unsettled = {key: PENDING_UNSETTLED_DIRECTORY}

    first: dict[PendingKey, PendingValue] = {}
    merge_pending(first, timestamped)
    merge_pending(first, unsettled)
    assert first[key] == PENDING_UNSETTLED_DIRECTORY

    second: dict[PendingKey, PendingValue] = {}
    merge_pending(second, unsettled)
    merge_pending(second, timestamped)
    assert second[key] == PENDING_UNSETTLED_DIRECTORY


def test_merge_pending_keeps_exact_and_directory_watches_at_one_path(
    tmp_path: Path,
) -> None:
    """The structural collision: one parse can sign ``inc`` as an exact file
    candidate while another signs it as a watched directory past the cap. The keys
    carry their kind, so both watches survive; a file created inside ``inc`` still
    stales the record even though ``inc`` itself is not a file."""
    directory = tmp_path / "inc"
    directory.mkdir()
    exact = pending_signature([directory])
    watched = pending_signature([directory / f"{n}.h" for n in range(1025)])

    merged: dict[PendingKey, PendingValue] = {}
    merge_pending(merged, exact)
    merge_pending(merged, watched)

    assert pending_file_key(directory) in merged
    assert pending_directory_key(directory) in merged
    fingerprint = pending_fingerprint(merged)
    assert not pending_changed(fingerprint)
    (directory / "x.h").write_text("#define X 1\n", encoding="utf-8")
    assert pending_changed(fingerprint)


def test_memoized_negative_lookup_keeps_the_real_lookup_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two units share one memoized missing include. When the file appears after
    the first unit's real lookup, the second unit's reuse still carries that first
    time, so a past-cap directory is unsettled instead of stable against the second
    unit's later closure."""
    root = tmp_path.resolve()
    include_dir = root / "inc"
    include_dir.mkdir()
    names = [f"m{n}.h" for n in range(513)]
    text = "".join(f"#include <{name}>\n" for name in names)
    _write(root, {"a.c": text, "b.c": text})
    args = [f"{compile_db.WORKING_DIRECTORY_FLAG}{root}", "-Iinc"]
    memo = ClosureMemo()
    base = time.time_ns()
    old = base - 10_000_000_000
    os.utime(include_dir, ns=(old, old))

    monkeypatch.setattr(time, "time_ns", lambda: base)
    first: dict[Path, int] = {}
    lexical_closure(
        root / "a.c", args, lambda path: path.is_relative_to(root), memo, first
    )

    (include_dir / names[0]).write_text("#define M0 1\n", encoding="utf-8")
    changed = base + 1_000_000_000
    os.utime(include_dir, ns=(changed, changed))
    monkeypatch.setattr(time, "time_ns", lambda: base + 10_000_000_000)
    second: dict[Path, int] = {}
    lexical_closure(
        root / "b.c", args, lambda path: path.is_relative_to(root), memo, second
    )

    assert second[include_dir / names[0]] == base
    signature = pending_signature(second)
    assert signature[pending_directory_key(include_dir)] == PENDING_UNSETTLED_DIRECTORY


def test_source_analyse_recaps_exact_watches_across_units(tmp_path: Path) -> None:
    """The stored record, not only each parse, is capped: two units below the cap
    can name more than 1,024 exact candidates together. The analysis watches their
    directories rather than serializing every exact path."""
    count = 260
    _write(
        tmp_path,
        {
            "a.cpp": "".join(f"#include <a{n}.h>\n" for n in range(count)),
            "b.cpp": "".join(f"#include <b{n}.h>\n" for n in range(count)),
        },
    )
    (tmp_path / "inc").mkdir()
    db = _db(
        tmp_path,
        [
            {"file": "a.cpp", "args": ["-Iinc", "-ferror-limit=0"]},
            {"file": "b.cpp", "args": ["-Iinc", "-ferror-limit=0"]},
        ],
    )

    analyse = _run(tmp_path, ["a.cpp", "b.cpp"], db)

    assert not any(kind == "file" for _path, kind in analyse.pending)
    assert pending_directory_key(tmp_path) in analyse.pending
    assert pending_directory_key(tmp_path / "inc") in analyse.pending


def test_unresolved_include_paths_signs_a_late_file_missing(tmp_path: Path) -> None:
    """A file appearing between clang's failed lookup and the signature is still
    signed missing, so the next build parses again."""
    _write(tmp_path, {"main.cpp": '#include "late.h"\n'})
    args = [f"-working-directory={tmp_path}", "-std=c++17"]
    tu = libclang_parser.parse_translation_unit(tmp_path / "main.cpp", args)
    (tmp_path / "late.h").write_text("", encoding="utf-8")

    assert libclang_parser.unresolved_include_paths(tu, args) == {
        pending_file_key(tmp_path / "late.h"): None
    }


def test_unresolved_include_paths_marks_a_past_cap_late_file_unsettled(
    tmp_path: Path,
) -> None:
    """Past the cap, a file appearing between clang's failed lookup and the
    signature leaves its watched directory unsettled: the next build parses again,
    where a post-parse directory time would already hide the file."""
    include_dirs = [tmp_path / f"inc{n}" for n in range(4)]
    for directory in include_dirs:
        directory.mkdir()
    names = [f"m{n}.h" for n in range(205)]
    _write(
        tmp_path,
        {"main.cpp": "".join(f"#include <{name}>\n" for name in names)},
    )
    old = time.time_ns() - 10_000_000_000
    for directory in [tmp_path, *include_dirs]:
        os.utime(directory, ns=(old, old))
    args = [
        f"-working-directory={tmp_path}",
        "-std=c++17",
        "-ferror-limit=0",
    ]
    for directory in include_dirs:
        args += ["-I", str(directory)]
    tu = libclang_parser.parse_translation_unit(tmp_path / "main.cpp", args)

    # the race the signature must not hide: the file appears after clang's lookup
    # but before the watched directories are signed
    (include_dirs[0] / names[0]).write_text("#define M0 1\n", encoding="utf-8")
    pending = libclang_parser.unresolved_include_paths(tu, args)

    assert (
        pending[pending_directory_key(include_dirs[0])]
        == PENDING_UNSETTLED_DIRECTORY
    )
    for directory in [tmp_path, *include_dirs[1:]]:
        assert isinstance(pending[pending_directory_key(directory)], int)
    assert pending_changed(pending_fingerprint(pending)) is True


def test_unresolved_include_paths_does_not_walk_without_an_error() -> None:
    """The common parse with no error or fatal diagnostic skips the cursor walk."""
    class Cursor:
        def get_children(self):
            raise AssertionError("walked")

    class Unit:
        diagnostics = []
        cursor = Cursor()

    assert libclang_parser.unresolved_include_paths(Unit(), []) == {}


def test_unresolved_include_paths_names_each_miss(tmp_path: Path) -> None:
    """Every inclusion directive libclang could not resolve (clang keeps
    preprocessing after the first "file not found", so each one is a cursor with
    no included file) names its candidate paths; a resolved include and a
    directive in an ``#if 0`` arm name none."""
    _write(
        tmp_path,
        {
            "main.cpp": (
                '#include "a.h"\n'
                "#include <b.h>\n"
                "#if 0\n"
                '#include "dead.h"\n'
                "#endif\n"
                '#include "ok.h"\n'
            ),
            "ok.h": "",
        },
    )
    args = [
        f"-working-directory={tmp_path}",
        "-std=c++17",
        "-iquote",
        "q",
        "-Ii",
    ]
    tu = libclang_parser.parse_translation_unit(tmp_path / "main.cpp", args)
    pending = libclang_parser.unresolved_include_paths(tu, args)

    expected: dict[PendingKey, PendingValue] = {}
    for name in ("a.h", "b.h"):
        for directory in (tmp_path, tmp_path / "q", tmp_path / "i"):
            expected[pending_file_key(directory / name)] = None
    assert pending == expected


def test_unresolved_include_paths_covers_include_next_and_forced(
    tmp_path: Path,
) -> None:
    """An ``#include_next`` names the directories after the one the including
    file was found in; a forced include (``-include``), which has no including
    file, names the working directory first."""
    _write(
        tmp_path,
        {
            "main.cpp": '#include "next.h"\n',
            "inc/next.h": '#include_next "next.h"\n',
        },
    )
    args = [
        f"-working-directory={tmp_path}",
        "-std=c++17",
        "-Iinc",
        "-Iinc2",
        "-include",
        "forced.h",
    ]
    tu = libclang_parser.parse_translation_unit(tmp_path / "main.cpp", args)
    pending = libclang_parser.unresolved_include_paths(tu, args)

    assert pending == {
        pending_file_key(tmp_path / "inc2" / "next.h"): None,
        pending_file_key(tmp_path / "forced.h"): None,
        pending_file_key(tmp_path / "inc" / "forced.h"): None,
        pending_file_key(tmp_path / "inc2" / "forced.h"): None,
    }


def test_a_parse_before_the_include_exists_reads_it_when_it_appears(
    tmp_path: Path,
) -> None:
    """The regression: a marker behind ``#ifdef CFG`` stays hidden while
    ``cfg.h`` is missing, the places it would be found are watched, and the
    analysis reads it the moment the file appears."""
    _write(
        tmp_path,
        {
            "main.cpp": (
                "#include <cfg.h>\n#ifdef CFG\n// @gated, IMPL_GATED, impl\n#endif\n"
            ),
        },
    )
    db = _db(tmp_path, [{"file": "main.cpp", "args": ["-Igen"]}])

    analyse = _run(tmp_path, ["main.cpp"], db)
    assert not analyse.oneline_needs
    # the includer's directory, then the ``-I`` one, watch the name
    assert analyse.pending == {
        pending_file_key(tmp_path / "cfg.h"): None,
        pending_file_key(tmp_path / "gen" / "cfg.h"): None,
    }
    assert pending_changed(pending_fingerprint(analyse.pending)) is False

    (tmp_path / "gen").mkdir()
    (tmp_path / "gen" / "cfg.h").write_text("#define CFG 1\n", encoding="utf-8")
    assert pending_changed(pending_fingerprint(analyse.pending)) is True
    analyse = _run(tmp_path, ["main.cpp"], db)
    assert {n.need["id"] for n in analyse.oneline_needs} == {"IMPL_GATED"}


def test_a_unit_record_goes_stale_when_an_unresolved_include_appears(
    tmp_path: Path,
) -> None:
    """A memoized unit record is fresh while its unresolved includes resolve
    nowhere, stale the moment a file sits at one of the paths."""
    record = UnitRecord(
        fingerprint=(),
        main_mtime=0,
        decision=None,
        triple=None,  # type: ignore[arg-type]
    )
    record.pending = ((pending_file_key(tmp_path / "inc" / "later.h"), None),)
    assert record.fresh((), 0)
    (tmp_path / "inc").mkdir()
    (tmp_path / "inc" / "later.h").write_text("", encoding="utf-8")
    assert not record.fresh((), 0)


def test_a_header_read_through_units_watches_its_pending(tmp_path: Path) -> None:
    """A header with no entry of its own is read through every unit that includes
    it (ubcode#4866); an include one of them could not resolve is kept on the
    record the Sphinx env memoizes, so it joins ``SourceAnalyse.pending``."""
    _write(
        tmp_path,
        {
            "unity.cpp": '#include "h.h"\n',
            "h.h": "#include <gen.h>\n#ifdef GEN\n// @gen, IMPL_GEN, impl\n#endif\n",
        },
    )
    db = _db(tmp_path, [{"file": "unity.cpp", "args": ["-Igen"]}])
    memo: dict = {}

    def run() -> SourceAnalyse:
        analyse = SourceAnalyse(
            SourceAnalyseConfig(
                src_files=[tmp_path / "h.h"],
                src_dir=tmp_path,
                get_need_id_refs=False,
                get_oneline_needs=True,
                get_multiline_needs=False,
                preprocessor=PreprocessorConfig(compile_commands=db),
            )
        )
        analyse.git_remote_url = None
        analyse.git_commit_rev = None
        analyse.unit_memo = memo
        analyse.run(log_summary=False)
        return analyse

    analyse = run()
    assert not analyse.oneline_needs
    assert pending_file_key(tmp_path / "gen" / "gen.h") in analyse.pending
    # the unit record itself watches the miss, so a build that reuses it sees it
    records = list(memo.values())
    assert len(records) == 1
    assert dict(records[0].pending) == analyse.pending

    # when the include appears the record is stale and the next run reads it
    (tmp_path / "gen").mkdir()
    (tmp_path / "gen" / "gen.h").write_text("#define GEN 1\n", encoding="utf-8")
    assert not records[0].fresh(records[0].fingerprint, records[0].main_mtime)
    analyse = run()
    assert {n.need["id"] for n in analyse.oneline_needs} == {"IMPL_GEN"}


def test_an_include_appearing_outside_the_scope_rereads_the_host(
    tmp_path: Path, make_app
) -> None:
    """The end-to-end regression (#2584): a header resolvable only on an include
    directory OUTSIDE the directive's scope appears between builds; the next
    build re-reads the hosting document (no ``-E``) and the marker behind the
    header's define is extracted."""
    src = tmp_path / "src"
    _project(
        tmp_path,
        files={
            "src/main.cpp": (
                "#include <cfg.h>\n#ifdef CFG\n// @gated, IMPL_GATED, impl\n#endif\n"
            ),
            "src/compile_commands.json": json.dumps(
                [
                    {
                        "directory": str(src),
                        "file": "main.cpp",
                        "arguments": [
                            "clang++",
                            "-std=c++17",
                            "-I../inc",
                            "-c",
                            "main.cpp",
                        ],
                    }
                ]
            ),
        },
        toml_extra="\n[codelinks.projects.src.analyse.preprocessor]\n",
    )

    first = _build(tmp_path, make_app)
    assert "IMPL_GATED" not in _json(first)["needs"]

    inc = tmp_path / "inc"
    inc.mkdir()
    (inc / "cfg.h").write_text("#define CFG 1\n", encoding="utf-8")
    app = _build(tmp_path, make_app, freshenv=False)

    # the host was read again and the marker behind the header's define found:
    # before the fix the parse stayed "fresh" and the marker stayed hidden
    assert "IMPL_GATED" in _json(app)["needs"]
