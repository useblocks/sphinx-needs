"""A C/C++ parse made before an included file existed is read again once it appears
(#2584, the twin of useblocks/ubcode#4971).

clang reports an ``#include`` it cannot find as ``'<name>' file not found`` and goes on
without it, so the macros the file would define decide no ``#if`` arm. The analysis
records every place the compiler would have found each such file
(:class:`~sphinx_codelinks.analyse.pending.Pending`), and a scope, a config-only scan and
a header unit go stale as soon as a file is at one of them. These tests pin the record,
the places, the routes that make it, the walk it costs, and the builds that read it.
"""

import json
import os
import pickle
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from sphinx.testing.util import SphinxTestApp
from sphinx.util.console import strip_colors

pytest.importorskip("clang.cindex")

from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.pending import (
    MAX_PATHS,
    TICK_NS,
    UNSETTLED,
    Pending,
)
from sphinx_codelinks.analyse.preproc import libclang_parser, loader
from sphinx_codelinks.analyse.preproc.headers import UnitKey, UnitRecord
from sphinx_codelinks.analyse.preproc.includer import (
    IncludeDirective,
    SearchPath,
    candidates,
    directive_form,
)
from sphinx_codelinks.config import PreprocessorConfig, SourceAnalyseConfig

from .test_need_id_refs import _build, _json, _project
from .test_preproc_includer import _db, _write

# -- the record ----------------------------------------------------------------------


def _paths(*names: str) -> list[Path]:
    return [Path(name) for name in names]


def test_a_record_is_ordered_deduplicated_and_capped() -> None:
    """A record keeps each path once, in the order the compiler looks them up, up to
    :data:`MAX_PATHS`; past that the directories they are in, each once, with their
    times. It holds while no path of it is a file and every directory has its time: a
    directory where a path is expected is not a file."""
    record = Pending.of(_paths("b/x.h", "a/x.h", "b/x.h"), 0, lambda _: None)
    assert record == Pending(paths=(Path("b/x.h"), Path("a/x.h")))
    assert record.holds(lambda _: False, lambda _: None)
    assert not record.holds(lambda path: path == Path("a/x.h"), lambda _: None)
    assert record.holds(lambda _: False, lambda _: 1), "a directory is no file"
    assert Pending().holds(lambda _: True, lambda _: 1), "nothing missing"

    def many(count: int) -> list[Path]:
        return [Path(f"d{at % 3}/x{at}.h") for at in range(count)]

    at_cap = Pending.of(many(MAX_PATHS), 0, lambda _: None)
    assert (len(at_cap.paths), at_cap.dirs) == (MAX_PATHS, ())

    def time_of(directory: Path) -> int | None:
        return 5 if directory == Path("d1") else None

    past = Pending.of(many(MAX_PATHS + 1), 10 * TICK_NS, time_of)
    assert past == Pending(
        dirs=((Path("d0"), None), (Path("d1"), 5), (Path("d2"), None))
    )
    assert past.holds(lambda _: True, time_of), "past the cap, the directories decide"
    assert not past.holds(lambda _: False, lambda d: 6 if d == Path("d1") else None)
    assert not past.holds(lambda _: False, lambda _: 5), "a directory that appears"


def test_a_directory_past_the_cap_is_recorded_by_its_state(tmp_path: Path) -> None:
    """Past the cap, a directory whose time is not older than the parse's start less
    one tick may have gained a file the parse did not see: it is recorded unsettled,
    which no directory's time matches, so the next build parses again; one older is
    recorded as it is; one that does not exist as missing, stale only once it appears,
    and never through an ancestor, whose other files change nothing."""
    started = 100 * TICK_NS
    times = {
        Path("old"): started - TICK_NS - 1,
        Path("edge"): started - TICK_NS,
        Path("during"): started + 5,
    }
    candidates = [
        Path(directory) / f"{at}.h"
        for directory in ("old", "edge", "during", "gone")
        for at in range(MAX_PATHS // 4 + 1)
    ]
    record = Pending.of(candidates, started, times.get)
    assert record.dirs == (
        (Path("old"), started - TICK_NS - 1),
        (Path("edge"), UNSETTLED),
        (Path("during"), UNSETTLED),
        (Path("gone"), None),
    )
    assert not record.holds(lambda _: False, times.get), "the next build parses again"
    later = Pending.of(candidates, started + 60 * TICK_NS, times.get)
    assert later.holds(lambda _: False, times.get), "and then settles"

    # on disk: a directory not there yet is watched itself, not its parent
    deep = [tmp_path / "build" / "gen" / f"{at}.h" for at in range(MAX_PATHS + 1)]
    record = Pending.of(deep, time.time_ns())
    assert record.dirs == ((tmp_path / "build" / "gen", None),)
    (tmp_path / "notes.txt").write_text("unrelated\n")
    (tmp_path / "build").mkdir()
    assert record.holds(), "the parent's changes are not the record's"
    (tmp_path / "build" / "gen").mkdir()
    assert not record.holds(), "the directory appeared"


def test_merged_records_never_lose_a_watch() -> None:
    """An analysis' record merges every parse's: every path once, in order, and every
    directory, one recorded with two times unsettled. Past the cap the merged paths'
    directories take their place, read against the analysis' start."""
    one = Pending(paths=(Path("a/x.h"), Path("b/x.h")), dirs=((Path("d"), 1),))
    two = Pending(paths=(Path("b/x.h"), Path("c/y.h")), dirs=((Path("d"), 1),))
    assert Pending.merged([one, two], 0) == Pending(
        paths=(Path("a/x.h"), Path("b/x.h"), Path("c/y.h")), dirs=((Path("d"), 1),)
    )
    moved = Pending(dirs=((Path("d"), 2), (Path("e"), None)))
    assert Pending.merged([one, moved], 0).dirs == (
        (Path("d"), UNSETTLED),
        (Path("e"), None),
    )
    assert Pending.merged([], 0) == Pending()

    # each record within the cap, together past it
    halves = [
        Pending(paths=tuple(Path(f"{side}/{at}.h") for at in range(MAX_PATHS // 2 + 1)))
        for side in ("p", "q")
    ]
    started = 100 * TICK_NS
    times = {Path("p"): started - 2 * TICK_NS, Path("q"): started}
    merged = Pending.merged(halves, started, times.get)
    assert merged == Pending(
        dirs=((Path("p"), started - 2 * TICK_NS), (Path("q"), UNSETTLED))
    )
    # a directory a record kept already, with another time, is unsettled too
    kept = Pending(dirs=((Path("p"), started - 3 * TICK_NS),))
    assert Pending.merged([*halves, kept], started, times.get).dirs == (
        (Path("p"), UNSETTLED),
        (Path("q"), UNSETTLED),
    )


@pytest.mark.parametrize(
    ("text", "form"),
    [
        pytest.param(b"#include <a.h>", (True, False), id="angled"),
        pytest.param(b'#  include   "b.h"', (False, False), id="quoted"),
        pytest.param(b"#include_next <c.h>", (True, True), id="next"),
        pytest.param(b"# /* c */ include_next <x.h>", (True, True), id="comment"),
        pytest.param(
            b'#include /* <x> */ "a.h"', (False, False), id="angles-in-comment"
        ),
        pytest.param(b"#include HDR", (False, False), id="computed"),
        pytest.param(b"#import <s4.h>", (True, False), id="import"),
        pytest.param(b"#include_nextish <d.h>", (True, False), id="not-next"),
        pytest.param(b"#include \\\n  <s7.h>", (True, False), id="continued"),
        pytest.param(b"", (False, False), id="empty"),
    ],
)
def test_the_form_is_read_from_the_directive(
    text: bytes, form: tuple[bool, bool]
) -> None:
    """A directive's form is its last byte, and ``#include_next`` its keyword after the
    ``#`` and any comment; a name written through a macro reads as quoted."""
    assert directive_form(text) == form


# -- the places ----------------------------------------------------------------------


def _parse(root: Path, main: str, flags: list[str]) -> tuple[object, list[str]]:
    args = [f"-working-directory={root}", "-nostdinc", *flags]
    return libclang_parser.parse_translation_unit(root / main, args), args


def test_the_candidates_follow_the_search_order(tmp_path: Path) -> None:
    """A quoted name from its including file's directory, then ``-iquote``, then the
    include path; an angled one the same, as clang looks a missing angled name up
    again as a quoted one; a command's own from the working directory, then as a
    quoted one; an ``#include_next`` from the directories after its including file's,
    never that file."""
    _write(
        tmp_path,
        {
            "src/main.c": '#include "gen.h"\n#include <sys.h>\n#include <next.h>\n',
            "a/next.h": "#include_next <next.h>\n",
            "q/.keep": "",
            "s/.keep": "",
        },
    )
    tu, args = _parse(
        tmp_path,
        "src/main.c",
        [
            "-iquote",
            "q",
            "-Ia",
            "-isystem",
            "s",
            "-idirafter",
            "z",
            "-imacros",
            "cfg.h",
        ],
    )

    record = libclang_parser.pending_of(tu, args, time.time_ns())

    def under(directory: str, name: str) -> Path:
        return tmp_path / directory / name

    search = ("q", "a", "s", "z")
    assert record.paths == (
        # -imacros: the working directory first, then as a quoted name
        tmp_path / "cfg.h",
        *(under(d, "cfg.h") for d in search),
        # quoted
        under("src", "gen.h"),
        *(under(d, "gen.h") for d in search),
        # angled: the quoted list too
        under("src", "sys.h"),
        *(under(d, "sys.h") for d in search),
        # #include_next in a/next.h: after `a`, never a/next.h itself
        under("s", "next.h"),
        under("z", "next.h"),
    )
    assert not record.dirs


@pytest.mark.parametrize(
    ("form", "found_in"),
    [
        pytest.param("<foo.h>", "q", id="angled-in-an-iquote-directory"),
        pytest.param('"foo.h"', "q", id="quoted-in-an-iquote-directory"),
        pytest.param("<foo.h>", "a", id="angled-in-an-include-directory"),
        pytest.param("<foo.h>", "elsewhere", id="on-no-search-directory"),
    ],
)
def test_the_including_file_of_an_include_next_is_never_a_place(
    tmp_path: Path, form: str, found_in: str
) -> None:
    """The file an ``#include_next`` is in exists: were it a place, the record would
    be stale from the start. So it is never one, also where the lookup starts from the
    beginning because the file was found on no directory its form searches (an angled
    one in a header found through ``-iquote``)."""
    including = tmp_path / found_in / "foo.h"
    _write(tmp_path, {f"{found_in}/foo.h": f"#include_next {form}\n"})
    search = SearchPath(
        quote=(tmp_path / "q",), angled=(tmp_path / "a", tmp_path / "s")
    )
    directive = IncludeDirective(
        "foo.h", angled=form.startswith("<"), line=1, next=True
    )

    places = candidates(directive, including, search)

    assert including not in places
    assert places, "the other places are kept"
    assert all(place.name == "foo.h" for place in places)


def test_a_file_that_appears_after_the_lookup_still_makes_the_record_stale(
    tmp_path: Path,
) -> None:
    """Nothing is read of a place when the record is made: a file written between
    clang's failed lookup and the record (a generator running beside the build) still
    makes the record stale, so the next build parses again."""
    _write(tmp_path, {"main.c": '#include "late.h"\n', "inc/.keep": ""})
    tu, args = _parse(tmp_path, "main.c", ["-Iinc"])
    (tmp_path / "inc" / "late.h").write_text("#define LATE 1\n")

    record = libclang_parser.pending_of(tu, args, time.time_ns())

    assert tmp_path / "inc" / "late.h" in record.paths
    assert not record.holds()


# -- the walk ------------------------------------------------------------------------


def _walks() -> int:
    return loader.costs()["walks"]


def test_a_parse_with_no_error_costs_no_walk(tmp_path: Path) -> None:
    """A missing file is a fatal error: a unit with no error has none, and its cursors
    are not walked for one, neither by the record nor by the analysis that reads it. A
    unit with one is walked once, counted with the engine's other walks."""
    _write(
        tmp_path,
        {"clean.cpp": "int c;\n", "missing.cpp": '#include "gone.h"\nint m;\n'},
    )
    db = _db(tmp_path, [{"file": "clean.cpp", "args": []}])
    tu, args = _parse(tmp_path, "clean.cpp", [])
    before = _walks()
    assert libclang_parser.pending_of(tu, args, time.time_ns()) == Pending()
    analyse = _analyse(tmp_path, ["clean.cpp"], db)
    assert analyse.pending == Pending()
    assert _walks() == before, "no diagnostic, no walk"

    tu, args = _parse(tmp_path, "missing.cpp", [])
    before = _walks()
    record = libclang_parser.pending_of(tu, args, time.time_ns())
    assert record.paths == (tmp_path / "gone.h",)
    assert _walks() == before + 1


# -- the routes ----------------------------------------------------------------------


def _analyse(
    root: Path,
    analysed: list[str],
    db: Path,
    memo: dict[UnitKey, UnitRecord] | None = None,
) -> SourceAnalyse:
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[root / name for name in analysed],
            src_dir=root,
            get_need_id_refs=False,
            get_oneline_needs=True,
            get_multiline_needs=False,
            preprocessor=PreprocessorConfig(compile_commands=db, std="c11"),
        ),
        unit_memo=memo,
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run(log_summary=False)
    return analyse


def _ids(analyse: SourceAnalyse) -> set[str]:
    return {need.need["id"] for need in analyse.oneline_needs}


#: a source whose arm ``FEATURE`` decides
FEATURE_MAIN = "#ifdef FEATURE\n// @On, IMPL_ON, impl\n#endif\nint f;\n"


@pytest.mark.parametrize(
    ("files", "flags", "appears"),
    [
        pytest.param(
            {"main.cpp": f'#include "gen.h"\n{FEATURE_MAIN}'}, [], "gen.h", id="quoted"
        ),
        pytest.param(
            {"main.cpp": FEATURE_MAIN}, ["-imacros", "gen.h"], "gen.h", id="imacros"
        ),
        pytest.param(
            {"main.cpp": FEATURE_MAIN},
            ["-include", "one.h", "-include", "two.h"],
            "two.h",
            id="the-second-dash-include",
        ),
        pytest.param(
            {
                "main.cpp": f"#include <gen.h>\n{FEATURE_MAIN}",
                "first/.keep": "",
                "second/.keep": "",
            },
            ["-Ifirst", "-I", "second"],
            "second/gen.h",
            id="the-second-include-directory",
        ),
        pytest.param(
            {
                "main.cpp": f"#include <gen.h>\n{FEATURE_MAIN}",
                "quoted/.keep": "",
                "angled/.keep": "",
            },
            ["-iquote", "quoted", "-Iangled"],
            "gen.h",
            id="angled-found-next-to-its-includer",
        ),
        pytest.param(
            {
                "main.cpp": f"#include <gen.h>\n{FEATURE_MAIN}",
                "quoted/.keep": "",
                "angled/.keep": "",
            },
            ["-iquote", "quoted", "-Iangled"],
            "quoted/gen.h",
            id="angled-found-in-an-iquote-directory",
        ),
        pytest.param(
            {
                "main.cpp": f'#include "sub/hdr.h"\n{FEATURE_MAIN}',
                "sub/hdr.h": '#pragma once\n#include "inner.h"\n',
            },
            [],
            "sub/inner.h",
            id="an-entered-headers-own",
        ),
        pytest.param(
            {
                "main.cpp": f"#include <stdlib.h>\n{FEATURE_MAIN}",
                "wrap/stdlib.h": "#pragma once\n#include_next <stdlib.h>\n",
                "sys/.keep": "",
            },
            ["-nostdinc", "-Iwrap", "-Isys"],
            "sys/stdlib.h",
            id="include-next-behind-a-wrapper",
        ),
        pytest.param(
            {
                "main.cpp": f"#include <stdlib.h>\n{FEATURE_MAIN}",
                "wrap1/stdlib.h": "#pragma once\n#include_next <stdlib.h>\n",
                "wrap2/stdlib.h": "#pragma once\n#include_next <stdlib.h>\n",
                "sys/.keep": "",
            },
            ["-nostdinc", "-Iwrap1", "-Iwrap2", "-Isys"],
            "sys/stdlib.h",
            id="include-next-behind-two-wrappers",
        ),
        pytest.param(
            {
                "main.cpp": f'#include "foo.h"\n{FEATURE_MAIN}',
                "q/foo.h": "#pragma once\n#include_next <foo.h>\n",
                "a/.keep": "",
            },
            ["-iquote", "q", "-Ia"],
            "a/foo.h",
            id="angled-include-next-behind-an-iquote-wrapper",
        ),
    ],
)
def test_a_missing_file_that_appears_reads_the_source_again(
    tmp_path: Path, files: dict[str, str], flags: list[str], appears: str
) -> None:
    """A source parsed through its own entry while a file it includes did not exist
    records where the compiler would have found it; the record holds while nothing
    appears (the wrapper of an ``#include_next`` is not one of the places), and stops
    holding once the file is written at the place the case names, where clang then
    finds it and its macro decides the arm."""
    _write(tmp_path, files)
    db = _db(tmp_path, [{"file": "main.cpp", "args": flags}])
    cold = _analyse(tmp_path, ["main.cpp"], db)
    assert _ids(cold) == set()
    assert cold.pending.holds()
    assert _analyse(tmp_path, ["main.cpp"], db).pending == cold.pending

    (tmp_path / appears).write_text("#define FEATURE 1\n")

    assert not cold.pending.holds()
    warm = _analyse(tmp_path, ["main.cpp"], db)
    assert _ids(warm) == {"IMPL_ON"}
    assert warm.pending.holds()


def test_each_missing_include_is_recorded_not_only_the_first(tmp_path: Path) -> None:
    """clang reports only the first missing file (a fatal error) but preprocesses on:
    the second appearing while the first is still missing makes the record stale, and
    the parse after it records the first alone."""
    _write(
        tmp_path,
        {
            "main.cpp": '#include "a.h"\n#include "b.h"\n'
            "#ifdef A\n// @A, IMPL_A, impl\n#endif\n"
            "#ifdef B\n// @B, IMPL_B, impl\n#endif\n"
        },
    )
    db = _db(tmp_path, [{"file": "main.cpp", "args": []}])
    cold = _analyse(tmp_path, ["main.cpp"], db)
    assert cold.pending.paths == (tmp_path / "a.h", tmp_path / "b.h")

    (tmp_path / "b.h").write_text("#define B 1\n")
    assert not cold.pending.holds()
    second = _analyse(tmp_path, ["main.cpp"], db)
    assert (_ids(second), second.pending.paths) == ({"IMPL_B"}, (tmp_path / "a.h",))


def test_a_directory_named_like_a_missing_include_is_not_the_file(
    tmp_path: Path,
) -> None:
    """clang takes a file of the include's name, never a directory: a ``foo/``
    directory next to ``#include "foo"`` leaves the record holding."""
    _write(tmp_path, {"main.cpp": f'#include "foo"\n{FEATURE_MAIN}', "foo/.keep": ""})
    db = _db(tmp_path, [{"file": "main.cpp", "args": []}])
    analyse = _analyse(tmp_path, ["main.cpp"], db)
    assert analyse.pending.paths == (tmp_path / "foo",)
    assert analyse.pending.holds()


def test_a_source_read_through_its_includer_records_what_the_includer_missed(
    tmp_path: Path,
) -> None:
    """A source with no entry, read through the unity entry that includes it after a
    header not generated yet: the includer's parse records it (in the walk that
    confirms the inclusion), and the source gains the arm once it appears."""
    _write(
        tmp_path,
        {
            "unity.cpp": '#include "gen.h"\n#include "a.cpp"\n',
            "a.cpp": FEATURE_MAIN,
        },
    )
    db = _db(tmp_path, [{"file": "unity.cpp", "args": []}])
    before = _walks()
    cold = _analyse(tmp_path, ["a.cpp"], db)
    assert _ids(cold) == set()
    assert cold.pending.paths == (tmp_path / "gen.h",)
    assert _walks() == before, "the walk that confirms the inclusion is shared"

    (tmp_path / "gen.h").write_text("#define FEATURE 1\n")

    assert not cold.pending.holds()
    assert _ids(_analyse(tmp_path, ["a.cpp"], db)) == {"IMPL_ON"}


def test_a_header_unit_record_goes_stale_when_its_missing_file_appears(
    tmp_path: Path,
) -> None:
    """The header pass: ``case.h`` is read through the entry that includes it, whose
    ``-imacros`` file is not there yet. The unit's record, kept between analyses,
    records it; once it appears the record is not fresh, the unit is parsed again, and
    ``case.h`` gains the arm. Nothing appearing, the record is reused."""
    _write(
        tmp_path,
        {
            "main.cpp": '#include "case.h"\n',
            "case.h": "#pragma once\n// @Base, H_BASE, impl\n"
            "#ifdef FEATURE\n// @On, H_ON, impl\n#endif\n",
        },
    )
    db = _db(tmp_path, [{"file": "main.cpp", "args": ["-imacros", "gen.h"]}])
    memo: dict[UnitKey, UnitRecord] = {}
    cold = _analyse(tmp_path, ["case.h"], db, memo)
    assert _ids(cold) == {"H_BASE"}
    (record,) = memo.values()
    assert tmp_path / "gen.h" in record.pending.paths
    assert cold.pending == record.pending
    _analyse(tmp_path, ["case.h"], db, memo)
    assert next(iter(memo.values())) is record, "nothing appeared: reused"

    (tmp_path / "gen.h").write_text("#define FEATURE 1\n")

    assert not record.fresh(record.fingerprint, record.main_mtime)
    warm = _analyse(tmp_path, ["case.h"], db, memo)
    assert _ids(warm) == {"H_BASE", "H_ON"}
    (again,) = memo.values()
    assert again is not record
    assert again.pending.holds()


@pytest.mark.parametrize(
    ("directories", "settling"),
    [
        pytest.param(MAX_PATHS + 76, True, id="over-the-cap"),
        pytest.param(10, False, id="within-the-cap"),
    ],
)
def test_a_missing_file_on_a_long_include_path(
    tmp_path: Path, directories: int, settling: bool
) -> None:
    """Up to the cap a missing file is recorded place by place; past it, by the
    directories (here 1,100 ``-I`` directories, so 1,101 places). The project
    directory, written just before the parse, is recorded unsettled, so the next
    analysis parses again once and then settles; within the cap there is nothing to
    settle. A file appearing in one of the directories, one that did not exist yet,
    makes the record stale."""
    _write(tmp_path, {"main.cpp": f"#include <gen.h>\n{FEATURE_MAIN}"})
    flags = [f"-Idir{at}" for at in range(directories)]
    db = _db(tmp_path, [{"file": "main.cpp", "args": flags}])
    cold = _analyse(tmp_path, ["main.cpp"], db)
    assert bool(cold.pending.dirs) is settling
    assert (len(cold.pending.paths) == directories + 1) is not settling
    # the project directory, as of a minute ago: settled from now on
    minute_ago = time.time() - 60
    os.utime(tmp_path, (minute_ago, minute_ago))
    assert cold.pending.holds() is not settling
    settled = _analyse(tmp_path, ["main.cpp"], db)
    assert settled.pending.holds()

    late = tmp_path / f"dir{directories // 2}"
    late.mkdir()
    (late / "gen.h").write_text("#define FEATURE 1\n")

    assert not settled.pending.holds()
    assert _ids(_analyse(tmp_path, ["main.cpp"], db)) == {"IMPL_ON"}


# -- the builds ----------------------------------------------------------------------

#: a source whose entry looks for a generated header in the build directory, outside
#: every scope, and an entry for the fixture's own source
GENERATED_PROJECT = {
    "toml_extra": (
        "\n[codelinks.projects.src.analyse.preprocessor]\n"
        'compile_commands = "../build/compile_commands.json"\n'
    ),
    "files": {
        "build/compile_commands.json": json.dumps(
            [
                {
                    "directory": ".",
                    "file": f"../src/{name}",
                    "arguments": ["clang++", "-Igen", "-c", f"../src/{name}"],
                }
                for name in ("refs.cpp", "a.cpp")
            ]
        ),
        "build/gen/.keep": "",
        "src/a.cpp": (
            '#include "config.h"\n'
            "#ifdef FEATURE\n// @a on, IMPL_A_ON, impl\n// @need-ids: REQ_001\n"
            "#endif\nvoid a() {}\n"
        ),
    },
}


def _generate(root: Path) -> None:
    (root / "build" / "gen" / "config.h").write_text("#define FEATURE 1\n")


def test_a_header_that_appears_outside_the_scope_reads_the_document_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """The first build is made before the build directory's ``config.h`` is
    generated: the marker behind its define is not extracted. An incremental build
    with nothing changed reads nothing; once the header is generated, though no traced
    file changed, the directive's document is read again and the marker is
    extracted."""
    _project(tmp_path, **GENERATED_PROJECT)
    app = _build(tmp_path, make_app)
    assert "IMPL_A_ON" not in _json(app)["needs"]
    assert app.env.codelinks_src_trace_scopes["index"][0].pending.paths

    app = _build(tmp_path, make_app, freshenv=False)
    assert "IMPL_A_ON" not in _json(app)["needs"]
    assert "0 changed" in strip_colors(app._status.getvalue())

    _generate(tmp_path)
    app = _build(tmp_path, make_app, freshenv=False)

    assert "IMPL_A_ON" in _json(app)["needs"]
    assert app.env.codelinks_src_trace_scopes["index"][0].pending.holds()


def test_a_header_that_appears_analyses_a_config_only_project_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """A project no directive traces is scanned again when a header its parses did
    not find is generated, though no discovered file changed: the reference behind
    its define is attached."""
    _project(tmp_path, **GENERATED_PROJECT)
    index = tmp_path / "docs" / "index.rst"
    text = index.read_text(encoding="utf-8")
    index.write_text(
        text.replace(".. src-trace::\n   :project: src\n", ""), encoding="utf-8"
    )
    app = _build(tmp_path, make_app)
    refs = _json(app)["needs"]["REQ_001"].get("code_url") or []
    assert not any("src/a.cpp" in url for url in refs)

    _generate(tmp_path)
    app = _build(tmp_path, make_app, freshenv=False)

    refs = _json(app)["needs"]["REQ_001"].get("code_url") or []
    assert any("src/a.cpp" in url for url in refs)


def test_an_environment_pickled_at_env_version_13_is_read_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """An environment of ``env_version`` 13 holds scope records with nothing pending,
    so a header generated after it was made would never be read: ``env_version`` 14
    is what has the build discard it and read every document again."""
    _project(tmp_path, **GENERATED_PROJECT)
    app = _build(tmp_path, make_app)
    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    assert env.version["sphinx_codelinks"] >= 14
    env.version["sphinx_codelinks"] = 13
    pickled.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))

    app = _build(tmp_path, make_app, freshenv=False)

    status = strip_colors(app._status.getvalue())
    assert (
        "loading pickled environment... failed: build environment version not current"
        in status
    )
