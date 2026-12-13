"""A translation unit read as written records what its read did not find (#2654).

A header no compilation-database entry lists is read through the units that include it
(:mod:`sphinx_codelinks.analyse.preproc.headers`). A unit whose arms no parse decides --
its target unknown, or every parse of it refused -- reads the project headers it
includes as written: its lexical closure, plus what a parse for the host included. Such
a unit records, like a unit whose target is known (#2584), every place where an include
its read looked for would be found: each ``#include`` line and forced include its
lexical closure could not resolve, and, when it had a parse, what that parse did not
find. So a file that appears at one of them reads the unit again, and the headers only
that file includes are read through it.

The kinds of unit (the same names as in the issue's twin in ubCode):

- K1 target unknown, the host parse succeeded;
- K2 target unknown, the host parse failed;
- K3 a parse succeeded on the "again" path, but the decision came back unknown;
- K4 every parse refused, the unit recorded as refused;
- K5 every parse refused, the decision unknown afterwards.

The cases: ``inc/`` is on the unit's include path, and ``deep.h`` carries a marker in an
``#if 0`` arm, which the header's read without an includer leaves out (a literal
decides) and a read as written keeps: the marker appearing is the header read through
the unit, again.
"""

import pickle
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from sphinx.testing.util import SphinxTestApp
from sphinx.util.console import strip_colors

pytest.importorskip("clang.cindex")

from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.pending import Pending
from sphinx_codelinks.analyse.preproc import compile_db, libclang_parser, loader
from sphinx_codelinks.analyse.preproc.headers import (
    ClosureMemo,
    ContributionKind,
    UnitKey,
    UnitRecord,
    lexical_closure,
)
from sphinx_codelinks.analyse.preproc.includer import IncludeDirective

from .test_need_id_refs import _build, _json, _project
from .test_preproc_headers import _analyse, _db, _ids, _write

#: a header with a marker only a read as written keeps
DEEP = "#pragma once\n#if 0\n// @deep, IMPL_DEEP, impl\n#endif\n"

#: what the missing file holds once it appears: it includes ``deep.h``
GEN = '#pragma once\n#include "deep.h"\n'

AARCH64 = "--target=aarch64-linux-gnu"


@dataclass(frozen=True)
class Kind:
    """How a unit comes to be read as written."""

    compiler: str
    flags: tuple[str, ...]
    refuse: Callable[[list[str]], bool] | None
    """Which parses of the unit's main file libclang refuses, by their arguments
    (``None``: as libclang decides)."""
    kind: ContributionKind
    """What the unit contributes to each file it includes."""


KINDS = {
    # xtensa: a target libclang does not model; the parse for the host succeeds
    "K1": Kind("xtensa-esp32-elf-gcc", (), None, ContributionKind.unknown),
    # the same, its command refused (a -std clang does not know): no parse at all
    "K2": Kind("xtensa-esp32-elf-gcc", ("-std=gnu2y",), None, ContributionKind.unknown),
    # a declared triple refused, the parse made again without it succeeds
    "K3": Kind(
        "clang",
        (AARCH64,),
        lambda args: AARCH64 in args,
        ContributionKind.unknown,
    ),
    # every parse refused, the target known: refused
    "K4": Kind("clang", ("-std=gnu2y",), None, ContributionKind.refused),
    # every parse refused, the triple refused last: unknown
    "K5": Kind("clang", (AARCH64,), lambda _args: True, ContributionKind.unknown),
}


@dataclass(frozen=True)
class Case:
    """A unit that looks for a file not there yet, and where it appears."""

    files: dict[str, str]
    flags: tuple[str, ...]
    appears: str
    deep: str = "inc/deep.h"
    extra: dict[str, str] = field(default_factory=dict)


CASES = {
    "C1": Case({"a.c": '#include "gen.h"\nint a;\n'}, ("-Iinc",), "inc/gen.h"),
    "C2": Case(
        {"a.c": '#include "mid.h"\nint a;\n', "inc/mid.h": '#include "gen.h"\n'},
        ("-Iinc",),
        "inc/gen.h",
    ),
    "C3": Case({"a.c": "int a;\n"}, ("-Iinc", "-include", "gen.h"), "inc/gen.h"),
    "C4": Case({"a.c": "#include <gen.h>\nint a;\n"}, ("-Iinc",), "inc/gen.h"),
    "C5": Case(
        {"a.c": '#if 0\n#include "gen.h"\n#endif\nint a;\n'}, ("-Iinc",), "inc/gen.h"
    ),
    "C6": Case(
        {
            "a.c": '#include "gen.h"\nint a;\n',
            "inc1/gen.h": '#pragma once\n#include_next "gen.h"\n',
        },
        ("-Iinc1", "-Iinc2"),
        "inc2/gen.h",
        deep="inc2/deep.h",
    ),
}


class Run:
    """One unit's analyses over one memo, the way successive builds share it."""

    def __init__(
        self, root: Path, kind: Kind, case: Case, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.root = root
        self.case = case
        self.parsed = 0
        self.reads = 0
        """How many parses of the unit's main file libclang read."""
        _write(root, {**case.files, case.deep: DEEP, **case.extra})
        flags = [*kind.flags, *case.flags]
        self.db = _db(root, [{"file": "a.c", "compiler": kind.compiler, "args": flags}])
        self.memo: dict[UnitKey, UnitRecord] = {}
        real_parse = libclang_parser.parse_translation_unit
        refusal = loader.load_clang_cindex().TranslationUnitLoadError

        def parse(file_path: Path, args: list[str]) -> object:
            if (
                kind.refuse is not None
                and file_path.name == "a.c"
                and kind.refuse(args)
            ):
                raise refusal("refused")
            tu = real_parse(file_path, args)
            if file_path.name == "a.c":
                self.reads += 1
            return tu

        monkeypatch.setattr(libclang_parser, "parse_translation_unit", parse)
        real_unit = SourceAnalyse._parse_unit

        def spy(self_: SourceAnalyse, key: UnitKey, *args: object) -> UnitRecord:
            self.parsed += 1
            return real_unit(self_, key, *args)

        monkeypatch.setattr(SourceAnalyse, "_parse_unit", spy)

    def analyse(self) -> SourceAnalyse:
        return _analyse(self.root, [self.case.deep], self.db, memo=self.memo)

    @property
    def record(self) -> UnitRecord:
        (record,) = self.memo.values()
        return record

    def deep_contributed(self) -> bool:
        deep = (self.root / self.case.deep).resolve()
        return deep in self.record.contributions

    def appear(self, name: str | None = None) -> None:
        _write(self.root, {name or self.case.appears: GEN})


@pytest.fixture(params=sorted(KINDS))
def kind(request: pytest.FixtureRequest) -> Iterator[tuple[str, Kind]]:
    yield request.param, KINDS[request.param]


def _check_kind(run: Run, kind: Kind) -> None:
    """The unit is read as written, as the kind says."""
    record = run.record
    assert record.triple is None, "read as written"
    assert all(each.kind is kind.kind for each in record.contributions.values())


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_file_that_appears_reads_an_as_written_unit_again(
    tmp_path: Path,
    kind: tuple[str, Kind],
    case: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """K1..K5 x C1..C6: the unit's record does not hold once the file it looked for
    appears, the unit is parsed again, and the header the new file includes is read
    through it (the marker only a read as written keeps appears)."""
    run = Run(tmp_path.resolve(), KINDS[kind[0]], CASES[case], monkeypatch)
    cold = run.analyse()
    _check_kind(run, kind[1])
    assert "IMPL_DEEP" not in _ids(cold)
    assert not run.deep_contributed()
    assert run.record.pending.holds()
    record = run.record

    run.appear()

    assert not record.pending.holds(), "the unit's record goes stale"
    assert not cold.pending.holds(), "and so does the analysis' (the scope's)"
    warm = run.analyse()
    assert run.parsed == 2, "parsed again"
    assert run.deep_contributed()
    assert "IMPL_DEEP" in _ids(warm)


def test_an_unrelated_file_leaves_the_record_holding(
    tmp_path: Path, kind: tuple[str, Kind], monkeypatch: pytest.MonkeyPatch
) -> None:
    """C7: with C1's record made, a file appears in ``inc/`` that the unit never
    looked for: the record holds, the unit is not parsed again; the path cap is far."""
    run = Run(tmp_path.resolve(), kind[1], CASES["C1"], monkeypatch)
    cold = run.analyse()
    record = run.record
    assert record.pending.paths and not record.pending.dirs, "within the cap"

    run.appear("inc/other.h")

    assert record.pending.holds()
    assert cold.pending.holds()
    run.analyse()
    assert run.parsed == 1
    assert run.record is record


def test_nothing_missing_records_nothing(
    tmp_path: Path, kind: tuple[str, Kind], monkeypatch: pytest.MonkeyPatch
) -> None:
    """C8: every file the unit looks for is there: the record is empty, it holds for
    ever, and the next analysis parses nothing."""
    case = CASES["C1"]
    case = Case(case.files, case.flags, case.appears, extra={case.appears: GEN})
    run = Run(tmp_path.resolve(), kind[1], case, monkeypatch)
    first = run.analyse()
    _check_kind(run, kind[1])
    assert run.record.pending == Pending()
    assert "IMPL_DEEP" in _ids(first)
    record = run.record

    second = run.analyse()

    assert run.parsed == 1
    assert run.record is record
    assert "IMPL_DEEP" in _ids(second)


def test_the_record_settles_after_the_file_appears(
    tmp_path: Path, kind: tuple[str, Kind], monkeypatch: pytest.MonkeyPatch
) -> None:
    """C9: after C1's second analysis, a third with nothing changed parses nothing:
    the record made once the file is there holds (no perpetual re-read)."""
    run = Run(tmp_path.resolve(), kind[1], CASES["C1"], monkeypatch)
    run.analyse()
    run.appear()
    run.analyse()
    assert run.parsed == 2
    record = run.record
    assert record.pending.holds()

    third = run.analyse()

    assert run.parsed == 2
    assert run.record is record
    assert "IMPL_DEEP" in _ids(third)


# -- what each half of the record sees ------------------------------------------------


def test_only_the_parse_sees_a_computed_include(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """K1, an ``#include`` written through a macro: the lexical closure cannot name it,
    the parse for the host reports it missing. The unit records it from that parse, and
    reads the header the file includes once it appears."""
    case = Case(
        {"a.c": '#define NAMED "gen.h"\n#include NAMED\nint a;\n'},
        ("-Iinc",),
        "inc/gen.h",
    )
    run = Run(tmp_path.resolve(), KINDS["K1"], case, monkeypatch)
    run.analyse()
    record = run.record
    assert run.root / "inc" / "gen.h" in record.pending.paths

    run.appear()

    assert not record.pending.holds()
    assert "IMPL_DEEP" in _ids(run.analyse())


def test_the_record_holds_the_closure_first_then_the_parse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """K1: the places of the lexical closure's unresolved lines first, in the order of
    its walk, then the parse's own, each path once: the parse's own come after, though
    its first missing file (a computed include, which only the parse can name) comes
    before the closure's in the source."""
    root = tmp_path.resolve()
    case = Case(
        {"a.c": '#define NAMED "two.h"\n#include NAMED\n#include "one.h"\nint a;\n'},
        ("-Iinc",),
        "inc/one.h",
    )
    run = Run(root, KINDS["K1"], case, monkeypatch)
    run.analyse()
    assert run.record.pending.paths == (
        root / "one.h",
        root / "inc" / "one.h",
        root / "two.h",
        root / "inc" / "two.h",
    )


# -- what the parse found -------------------------------------------------------------

#: a live system include the parse finds in clang's builtin directory, which the
#: lexical closure's search path does not hold
LIVE_SYSTEM = Case({"a.c": "#include <stddef.h>\nint a;\n"}, ("-Iinc",), "inc/stddef.h")


#: C10's variants: the line in a header the main file includes, and a forced include
LIVE_SYSTEM_VARIANTS = {
    "main": LIVE_SYSTEM,
    "header": Case(
        {
            "a.c": '#include "mid.h"\nint a;\n',
            "inc/mid.h": "#pragma once\n\n#include <stddef.h>\n",
        },
        ("-Iinc",),
        "inc/stddef.h",
    ),
    "forced": Case({"a.c": "int a;\n"}, ("-Iinc", "-include", "stddef.h"), "x"),
    # the second line's file skipped by its include guard: no new inclusion of it
    "guarded": Case(
        {
            "a.c": '#include <stdbool.h>\n#include "mid.h"\nint a;\n',
            "inc/mid.h": "#pragma once\n#include <stdbool.h>\n",
        },
        ("-Iinc",),
        "x",
    ),
}


@pytest.mark.parametrize("where", sorted(LIVE_SYSTEM_VARIANTS))
@pytest.mark.parametrize("name", ["K1", "K3"])
def test_a_line_the_parse_resolved_is_not_recorded(
    tmp_path: Path, name: str, where: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C10: a unit with a parse, whose only line the lexical closure could not resolve
    is a live ``#include <stddef.h>`` the parse found in clang's builtin directory (in
    its main file, in a header it includes, or a forced include, by its name): the
    record holds no place for it, so it is empty. A file appearing before the one the
    parse found is not watched, as for a unit whose target is known."""
    run = Run(tmp_path.resolve(), KINDS[name], LIVE_SYSTEM_VARIANTS[where], monkeypatch)
    run.analyse()
    assert run.reads == 1, "the unit had a parse"
    assert run.root / "inc" / "stddef.h" not in run.record.pending.paths
    assert run.record.pending == Pending()


@pytest.mark.parametrize("name", ["K1", "K3"])
def test_a_line_in_a_skipped_arm_is_recorded_though_the_parse_found_its_name(
    tmp_path: Path, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C11: the same line in an ``#if 0`` arm: the parse did not resolve that line, so
    its places are recorded, though the parse resolved another line of the same file
    (the lines are told apart, not the files), and a ``stddef.h`` created in ``inc/``
    reads the unit again, as written, with what it includes."""
    run = Run(tmp_path.resolve(), KINDS[name], SKIPPED_SYSTEM, monkeypatch)
    run.analyse()
    record = run.record
    assert record.pending.paths == (run.root / "inc" / "stddef.h",)

    run.appear()

    assert not record.pending.holds()
    warm = run.analyse()
    assert run.parsed == 2
    assert "IMPL_DEEP" in _ids(warm)


@pytest.mark.parametrize("name", ["K2", "K4", "K5"])
def test_a_unit_with_no_parse_records_every_unresolved_line(
    tmp_path: Path, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C12: a unit with no parse has nothing to except: the live ``#include
    <stddef.h>`` is recorded at every place its lookup searched (an angled name: the
    include path)."""
    run = Run(tmp_path.resolve(), KINDS[name], LIVE_SYSTEM, monkeypatch)
    run.analyse()
    assert run.reads == 0, "no parse"
    assert run.record.pending.paths == (run.root / "inc" / "stddef.h",)


# -- how the parse's lines are read ---------------------------------------------------

#: C11's unit: a skipped-arm system include in a file whose other line the parse resolved
SKIPPED_SYSTEM = Case(
    {
        "a.c": '#include "real.h"\n#if 0\n#include <stddef.h>\n#endif\nint a;\n',
        "inc/real.h": "#pragma once\n",
    },
    ("-Iinc",),
    "inc/stddef.h",
)

#: an unguarded header entered twice, whose ``<iso646.h>`` line is live in its second
#: entry only: the point query, made at the file's first entry, does not see it
TWICE_LATE = Case(
    {
        "a.c": (
            '#define TWICE 1\n#include "twice.h"\n#undef TWICE\n#include "twice.h"\n'
            "int a;\n"
        ),
        "twice.h": (
            "#ifdef TWICE\n#include <stdbool.h>\n#endif\n"
            "#ifndef TWICE\n#include <iso646.h>\n#endif\n"
        ),
    },
    ("-Iinc",),
    "x",
)

#: the same header whose one system line is live in its FIRST entry: the query answers
TWICE_FIRST = Case(
    {
        "a.c": (
            '#define TWICE 1\n#include "twice.h"\n#undef TWICE\n#include "twice.h"\n'
            "int a;\n"
        ),
        "twice.h": "#ifdef TWICE\n#include <stdbool.h>\n#endif\n",
    },
    ("-Iinc",),
    "x",
)

#: many kinds of line in one unit, no error: resolved in the main file and in a header,
#: a guarded re-include, a skipped arm, leading blanks, a trailing comment
MIXED = Case(
    {
        "a.c": (
            '#include <stdbool.h>\n#include "m.h"\n#if 0\n#include <iso646.h>\n'
            "#endif\n   #  include <stddef.h>\n#include <stdalign.h> /* trailing */\n"
            "int a;\n"
        ),
        "m.h": "#pragma once\n#include <stdbool.h>\n#include <stdnoreturn.h>\n",
    },
    ("-Iinc",),
    "x",
)

#: every unit with a parse the oracle compares, by name
ORACLE_CASES = {
    **CASES,
    **{f"C10-{where}": case for where, case in LIVE_SYSTEM_VARIANTS.items()},
    "C11": SKIPPED_SYSTEM,
    "twice-late": TWICE_LATE,
    "twice-first": TWICE_FIRST,
    "mixed": MIXED,
}


@pytest.mark.parametrize("case", sorted(ORACLE_CASES))
@pytest.mark.parametrize("name", ["K1", "K3"])
def test_the_point_query_answers_as_the_walk(
    tmp_path: Path, name: str, case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The oracle: for every line the lexical closure could not resolve, whether the
    parse resolved it, as the unit decides it (a point query at the line, the walk of
    the preprocessing record when the query cannot tell), equals membership in what
    the walk of every inclusion directive finds. It runs with whatever libclang the
    libclang tests run with, so it guards the query on any version."""
    asked: list[tuple[str, int, bool, bool]] = []
    real = libclang_parser.QueriedLines.resolved

    def spy(
        self: libclang_parser.QueriedLines,
        directive: IncludeDirective,
        including: Path,
    ) -> bool:
        answer = real(self, directive, including)
        walked, _ = libclang_parser.walked_lines(self.tu, self.working)
        asked.append(
            (
                including.name,
                directive.line,
                answer,
                walked.resolved(directive, including),
            )
        )
        return answer

    monkeypatch.setattr(libclang_parser.QueriedLines, "resolved", spy)
    run = Run(tmp_path.resolve(), KINDS[name], ORACLE_CASES[case], monkeypatch)
    run.analyse()

    assert asked, "the unit asked about at least one line"
    assert [(f, line, answer) for f, line, answer, _ in asked] == [
        (f, line, walked) for f, line, _, walked in asked
    ]


@pytest.mark.parametrize(
    ("case", "walks"),
    [
        pytest.param(LIVE_SYSTEM, 0, id="C10-main"),
        pytest.param(LIVE_SYSTEM_VARIANTS["header"], 0, id="C10-header"),
        # ``inc/mid.h`` includes only a header already entered, so nothing names a
        # location in its entry: the anchors' walk (``entry_starts``) finds one, and
        # stops there
        pytest.param(LIVE_SYSTEM_VARIANTS["guarded"], 1, id="C10-guarded"),
        pytest.param(SKIPPED_SYSTEM, 0, id="C11"),
        pytest.param(CASES["C5"], 0, id="C5"),
        pytest.param(TWICE_FIRST, 1, id="twice-first"),
        pytest.param(MIXED, 0, id="mixed"),
        pytest.param(TWICE_LATE, 1, id="twice-late"),
        pytest.param(LIVE_SYSTEM_VARIANTS["forced"], 1, id="C10-forced"),
        pytest.param(CASES["C1"], 1, id="C1-error"),
    ],
)
@pytest.mark.parametrize("name", ["K1", "K3"])
def test_the_preprocessing_record_is_walked_only_when_needed(
    tmp_path: Path, name: str, case: Case, walks: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A unit with a parse decides its lines by point queries, and walks its
    preprocessing record only when a query cannot tell (a line of a file the parse
    entered more than once), a forced include the closure did not resolve asks, or the
    parse has an error, whose missing files the record lists: then once, for
    everything. A unit with no error and no such line makes no walk, but the one that
    finds where a file's entry starts when nothing else names a location in it."""
    run = Run(tmp_path.resolve(), KINDS[name], case, monkeypatch)
    before = loader.costs()["walks"]
    run.analyse()
    assert loader.costs()["walks"] - before == walks


@pytest.mark.parametrize("case", [TWICE_LATE, TWICE_FIRST], ids=["late", "first"])
@pytest.mark.parametrize("name", ["K1", "K3"])
def test_a_line_live_in_any_entry_of_a_header_is_resolved(
    tmp_path: Path, name: str, case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A header entered twice: a system line live in either entry is resolved by the
    parse, so the record holds no place for it."""
    run = Run(tmp_path.resolve(), KINDS[name], case, monkeypatch)
    run.analyse()
    assert run.record.pending == Pending()


# -- where the lexical part looks (the places its own lookup searched) ----------------


def _written(line: str, skipped: bool) -> str:
    """``line`` as a unit's source holds it: in an ``#if 0`` arm for a unit with a
    parse (which would otherwise resolve or record it itself), live for one without."""
    return f"#if 0\n{line}\n#endif\nint a;\n" if skipped else f"{line}\nint a;\n"


#: a file already where the compiler, but not the lexical walk, would look for the
#: line, and the one place the walk searched: (files, flags, recorded), by whether the
#: line is skipped (a unit with a parse) or live
SEARCHED: dict[
    str, Callable[[bool], tuple[dict[str, str], tuple[str, ...], tuple[str, ...]]]
] = {
    # an angled name beside its includer: the walk looks an angled name up on the
    # include path only
    "C13": lambda skipped: (
        {"a.c": _written("#include <own.h>", skipped), "own.h": ""},
        ("-Iinc",),
        ("inc/own.h",),
    ),
    # an angled name in an -iquote directory, which only a quoted name searches
    "C14": lambda skipped: (
        {"a.c": _written("#include <q.h>", skipped), "q/q.h": ""},
        ("-Iinc", "-iquote", "q"),
        ("inc/q.h",),
    ),
    # an angled name under the sysroot, which the walk does not search
    "C15": lambda skipped: (
        {"a.c": _written("#include <sysx.h>", skipped), "sr/usr/include/sysx.h": ""},
        ("-Iinc", "--sysroot=sr"),
        ("inc/sysx.h",),
    ),
    # an #include_next in a file found on no search directory: the walk looks its name
    # up as an #include of its own form, so an angled one on the include path only
    "C16": lambda skipped: (
        {
            "a.c": '#include "sub/x.h"\nint a;\n',
            "sub/x.h": _written("#include_next <y.h>", skipped),
            "sub/y.h": "",
        },
        ("-Iinc",),
        ("inc/y.h",),
    ),
    "C16-iquote": lambda skipped: (
        {
            "a.c": '#include "sub/x.h"\nint a;\n',
            "sub/x.h": _written("#include_next <z.h>", skipped),
            "q/z.h": "",
        },
        ("-Iinc", "-iquote", "q"),
        ("inc/z.h",),
    ),
    # an #include_next whose name, through ``..``, names its own includer in a later
    # directory: the lookup never takes the including file, so the walk records no
    # place for it (``b/../a/x.h`` would be a file the moment it is recorded)
    "C17": lambda skipped: (
        {
            "a.c": '#include "x.h"\nint a;\n',
            "a/x.h": _written('#include_next "../a/x.h"', skipped),
            # a real later directory, so ``b/../a/x.h`` names the includer itself
            "b/other.h": "",
        },
        ("-Ia", "-Ib"),
        (),
    ),
}


def _searched_case(case: str, name: str) -> tuple[Case, tuple[str, ...]]:
    files, flags, recorded = SEARCHED[case](name in ("K1", "K3"))
    return Case(files, flags, "x"), recorded


@pytest.mark.parametrize("case", sorted(SEARCHED))
def test_the_lexical_part_records_where_its_lookup_searched(
    tmp_path: Path, kind: tuple[str, Kind], case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C13..C17: the lexical part of the record lists exactly the places the walk's
    own lookup searched for a line it did not resolve, not those where the compiler
    would look besides (an angled name beside its includer, in an ``-iquote``
    directory, under the sysroot). A file already at such a place leaves the record
    holding, and the next analysis parses nothing."""
    name, kind_ = kind
    shape, recorded = _searched_case(case, name)
    run = Run(tmp_path.resolve(), kind_, shape, monkeypatch)
    run.analyse()
    assert run.record.pending.paths == tuple(run.root / place for place in recorded)
    assert run.record.pending.holds()
    run.analyse()
    assert run.parsed == 1


#: every shape of this module's matrix but those made per kind (``SEARCHED``)
MATRIX: dict[str, Case] = {
    **CASES,
    **{f"C10-{where}": case for where, case in LIVE_SYSTEM_VARIANTS.items()},
    "C11": SKIPPED_SYSTEM,
    "twice-late": TWICE_LATE,
    "twice-first": TWICE_FIRST,
    "mixed": MIXED,
}


@pytest.mark.parametrize("case", sorted([*MATRIX, *SEARCHED]))
def test_a_record_holds_when_it_is_made(
    tmp_path: Path, kind: tuple[str, Kind], case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The invariant, for every kind and every case: no place of a record is a file
    when it is made, so it holds right after the analysis that made it, and an
    analysis with nothing changed parses nothing again."""
    name, kind_ = kind
    shape = MATRIX[case] if case in MATRIX else _searched_case(case, name)[0]
    run = Run(tmp_path.resolve(), kind_, shape, monkeypatch)
    run.analyse()
    assert run.record.pending.holds()
    run.analyse()
    assert run.parsed == 1


# -- the closure ---------------------------------------------------------------------


def test_the_closure_reports_where_its_unresolved_lines_would_be_found(
    tmp_path: Path,
) -> None:
    """The lexical closure gives the same files with or without the places, through a
    memo that does no more work for them; the places are those its own lookup
    searched (:func:`.includer.searched`), the forced includes' first (from the working
    directory), then each unresolved line in the order of the walk: an angled name on
    the include path only; an ``#include_next`` after its file's directory."""
    root = tmp_path.resolve()
    _write(
        root,
        {
            "a.c": '#include "x.h"\n#include <gone.h>\n',
            "inc1/x.h": '#include_next "x.h"\n#if 0\n#include "off.h"\n#endif\n',
        },
    )
    args = [
        f"{compile_db.WORKING_DIRECTORY_FLAG}{root}",
        "-Iinc1",
        "-Iinc2",
        "-include",
        "forced.h",
    ]

    def keep(path: Path) -> bool:
        return path.is_relative_to(root)

    plain_memo = ClosureMemo()
    plain = lexical_closure(root / "a.c", args, keep, plain_memo)
    memo = ClosureMemo()
    places: list[Path] = []
    files = lexical_closure(root / "a.c", args, keep, memo, missing=places)

    assert files == plain == {root / "inc1" / "x.h"}
    assert memo.work == plain_memo.work
    assert places == [
        root / "forced.h",
        root / "inc1" / "forced.h",
        root / "inc2" / "forced.h",
        # an angled name: where the walk looks one up, the include path
        root / "inc1" / "gone.h",
        root / "inc2" / "gone.h",
        root / "inc2" / "x.h",
        root / "inc1" / "off.h",
        root / "inc1" / "off.h",
        root / "inc2" / "off.h",
    ]


# -- the builds ----------------------------------------------------------------------

#: an xtensa entry (its target unknown) whose source includes a header generated in the
#: build directory, outside every scope; what it will include is in the scope
WRITTEN_PROJECT = {
    "toml_extra": (
        "\n[codelinks.projects.src.analyse.preprocessor]\n"
        'compile_commands = "../build/compile_commands.json"\n'
    ),
    "files": {
        "build/compile_commands.json": (
            "["
            '{"directory": ".", "file": "../src/refs.cpp",'
            ' "arguments": ["clang++", "-c", "../src/refs.cpp"]},'
            '{"directory": ".", "file": "../src/a.c",'
            ' "arguments": ["xtensa-esp32-elf-gcc", "-I../build/gen", "-I../src/inc",'
            ' "-c", "../src/a.c"]}'
            "]"
        ),
        "build/gen/.keep": "",
        "src/a.c": '#include "gen.h"\nint a;\n',
        "src/inc/deep.h": DEEP,
    },
}


def test_a_generated_header_reads_an_as_written_unit_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """K1 x C1 through Sphinx: the first build is made before ``gen.h`` is generated,
    outside every scope; an incremental build with nothing changed reads nothing; once
    it is generated the document is read again, the unit with it, and the marker of the
    header only ``gen.h`` includes is extracted."""
    _project(tmp_path, **WRITTEN_PROJECT)
    app = _build(tmp_path, make_app)
    assert "IMPL_DEEP" not in _json(app)["needs"]

    app = _build(tmp_path, make_app, freshenv=False)
    assert "0 changed" in strip_colors(app._status.getvalue())

    (tmp_path / "build" / "gen" / "gen.h").write_text(GEN, encoding="utf-8")
    app = _build(tmp_path, make_app, freshenv=False)

    assert "IMPL_DEEP" in _json(app)["needs"]
    assert app.env.codelinks_src_trace_scopes["index"][0].pending.holds()


def test_the_kinds_are_what_they_say(
    tmp_path: Path, kind: tuple[str, Kind], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each kind's unit is read as written, refused (K4) or its target unknown (the
    others), after a parse of its main file that libclang read (K1, K3) or none (K2,
    K4, K5)."""
    case = CASES["C1"]
    case = Case(case.files, case.flags, case.appears, extra={case.appears: GEN})
    run = Run(tmp_path.resolve(), kind[1], case, monkeypatch)
    run.analyse()
    _check_kind(run, kind[1])
    assert run.record.contributions, "it includes gen.h and deep.h"
    assert run.record.decision.parse_refused is (kind[0] == "K4")
    assert run.record.decision.unknown is (kind[0] != "K4")
    assert run.reads == (1 if kind[0] in ("K1", "K3") else 0)


def test_an_environment_pickled_at_env_version_15_is_read_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """An environment of ``env_version`` 15 holds as-written unit records with nothing
    pending, which hold for ever, so a header generated after it was made would never
    be read through them: ``env_version`` 16 is what has the build discard it."""
    _project(tmp_path, **WRITTEN_PROJECT)
    app = _build(tmp_path, make_app)
    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    assert env.version["sphinx_codelinks"] >= 16
    env.version["sphinx_codelinks"] = 15
    pickled.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))

    app = _build(tmp_path, make_app, freshenv=False)

    status = strip_colors(app._status.getvalue())
    assert (
        "loading pickled environment... failed: build environment version not current"
        in status
    )
