# @Test suite for the in-memory include patterns, TEST_INCLUDE_GLOBS_1, test, [IMPL_INCLUDE_GLOBS_1]
"""The ``include`` patterns matched in memory (:class:`IncludeGlobs`) select exactly the
files the discovery walk selects with them.

The Doxygen plan types a need by the rules whose ``files`` match its file, and the
extraction reads the definitions of the files ``implementation.files`` matches, both
"as a ``source_discover.include`` pattern is". The walk is the only matcher the
``ignore`` binding offers, and the plan reads no file, so the patterns are matched by a
port; this suite walks a real tree with each pattern list and compares, over curated
patterns and a seeded random sample of the glob syntax.
"""

from __future__ import annotations

import os
import random
from pathlib import Path

import pytest
from ignore import WalkBuilder
from ignore.overrides import OverrideBuilder

from sphinx_codelinks.source_discover.source_discover import (
    BACKSLASH_SEPARATES,
    GitignoreGlobs,
    IncludeGlobs,
    glob_problem,
)

FILES = (
    "a.c",
    "b.h",
    "ab.c",
    "a b.c",
    "a,b.c",
    "a-b.c",
    "#a.c",
    "!a.c",
    "{a}.c",
    ".c",
    "src/a.c",
    "src/b.h",
    "src/.h",
    "src/x/a.c",
    "src/x/y/b.c",
    "src2/a.c",
    "x/src/a.c",
    "x/util.h",
    "y/util.h",
    "lib/b.c",
    "a/b/c.c",
    "SRC/a.c",
    "inc/f.h",
    # non-ASCII names: the walk matches a path's UTF-8 bytes, so ``?`` and a class take
    # one byte of them (review T-7)
    "é.c",
    "aé.c",
    "src/é/a.c",
    "src/é.c",
    # the directory patterns of the acceptance trial (``drivers/source/``)
    "drivers/source/drv.c",
    "drivers/include/drv.h",
    "source/top.c",
)

CURATED: tuple[tuple[str, ...], ...] = (
    ("**",),
    ("src/**",),
    ("*.c",),
    ("src/*.c",),
    ("/a.c",),
    ("src",),
    ("src/",),
    ("!src/**",),
    ("**/*.h",),
    ("src/**", "!src/x/**"),
    ("#x",),
    ("src/**/*.c",),
    ("s?c/*",),
    ("[sl]*/*.c",),
    ("{src,lib}/*.c",),
    ("src/**/",),
    ("a\\ b.c",),
    ("a b.c ",),
    ("*",),
    ("**/src/*",),
    ("src*",),
    ("x/**/util.h",),
    ("**/",),
    ("/**",),
    ("!*.h", "*.h"),
    ("**", "!src"),
    ("**", "!src/"),
    ("**", "!x/src"),
    ("{a,{b,c}}*",),
    ("**/**",),
    ("src/**/**",),
    ("[!a]*.c",),
    ("a[!b]c.c",),
    ("[]a]*",),
    ("\\#a.c",),
    ("\\!a.c",),
    ("{}a.c",),
    ("a**",),
    ("**a.c",),
    ("{**/a.c,b.h}",),
    ("src/{**,x}/a.c",),
    ("[a-c].c",),
    ("a,b.c",),
    ("\\{a\\}.c",),
    ("[{]a[}].c",),
    ("/src/x/",),
    ("!",),
    ("src/x",),
    ("src/x/**",),
    ("?.c",),
    ("??.c",),
    ("![^a]",),
    ("[!a]*",),
    ("src/[é]/a.c",),
    ("é.c",),
    ("src/é/**",),
    ("a[é].c",),
    ("source/",),
    ("source",),
    ("drivers/source/",),
    # a ``\`` next to ``**``: a separator on Windows, an escape elsewhere, as the walk
    # reads it on each platform (BACKSLASH_SEPARATES)
    ("**\\**",),
    ("**\\*.h",),
    ("src/**\\a.c",),
    ("x\\**",),
    ("src/\\\\**",),
)


def _walk(root: Path, patterns: tuple[str, ...]) -> set[str]:
    """The files the discovery walk lists below ``root`` with ``patterns`` as its
    ``include`` and every other filter off."""
    overrides = OverrideBuilder(root)
    for pattern in patterns:
        overrides.add(pattern)
    builder = WalkBuilder(root)
    builder.ignore(False)
    builder.parents(False)
    builder.git_ignore(False)
    builder.git_global(False)
    builder.git_exclude(False)
    builder.hidden(False)
    builder.overrides(overrides.build())
    return {
        entry.path().relative_to(root).as_posix()
        for entry in builder.build()
        if entry.path().is_file()
    }


@pytest.fixture(scope="module")
def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("include_globs")
    for relative in FILES:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    return root


def _on_disk(root: Path) -> list[str]:
    """The files the tree holds, as the file system names them: on a case-insensitive
    one (Windows, macOS by default) ``SRC/a.c`` is written into the directory ``src``
    made before it, so the walk can only list ``src/a.c``, and the patterns are matched
    against the names the walk can see."""
    return sorted(
        path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()
    )


def _selected(patterns: tuple[str, ...], files: list[str]) -> set[str]:
    globs = IncludeGlobs(patterns)
    return {path for path in files if globs.selects(path)}


@pytest.mark.parametrize("patterns", CURATED, ids=[" ".join(p) for p in CURATED])
def test_curated_patterns_select_what_the_walk_lists(
    tree: Path, patterns: tuple[str, ...]
) -> None:
    """Each shape of the syntax: anchoring, ``**`` in every position, negation and its
    order, directory-only patterns, a negated directory that is not walked, comments,
    escapes, classes and nested alternatives."""
    assert all(glob_problem(pattern) is None for pattern in patterns)
    assert _selected(patterns, _on_disk(tree)) == _walk(tree, patterns)


_PIECES = (
    "src",
    "a",
    "b",
    "x",
    "lib",
    ".c",
    ".h",
    "*",
    "**",
    "?",
    "/",
    "/",
    "[ab]",
    "[!a]",
    "[a-c]",
    "{a,b}",
    "{src,lib}",
    "{a,{b,c}}",
    "!",
    "\\",
    "-",
    "#",
    " ",
    ",",
    "é",
    "[é]",
    "[!é]",
)


def _random_patterns(seed: int) -> list[tuple[str, ...]]:
    """Pattern lists of one to three patterns, each one to five pieces of the syntax,
    sometimes negated; only those the glob library accepts."""
    rng = random.Random(seed)
    lists: list[tuple[str, ...]] = []
    while len(lists) < 400:
        patterns = []
        for _ in range(rng.randint(1, 3)):
            pattern = "".join(rng.choice(_PIECES) for _ in range(rng.randint(1, 5)))
            if rng.random() < 0.2:
                pattern = f"!{pattern}"
            patterns.append(pattern)
        if all(glob_problem(pattern) is None for pattern in patterns):
            lists.append(tuple(patterns))
    return lists


def test_random_patterns_select_what_the_walk_lists(tree: Path) -> None:
    """A seeded sample of 400 pattern lists drawn from the syntax's pieces: every list
    selects what the walk lists."""
    files = _on_disk(tree)
    differences = {
        patterns: (sorted(_selected(patterns, files)), sorted(_walk(tree, patterns)))
        for patterns in _random_patterns(4630)
        if _selected(patterns, files) != _walk(tree, patterns)
    }
    assert not differences, "\n".join(
        f"{patterns!r}: matched {got}, walked {walked}"
        for patterns, (got, walked) in list(differences.items())[:10]
    )


def test_no_pattern_selects_every_file() -> None:
    """An empty list selects every file, as an empty ``include`` walks every file."""
    assert all(IncludeGlobs([]).selects(path) for path in FILES)


@pytest.mark.parametrize(
    ("patterns", "windows", "elsewhere"),
    [
        pytest.param(
            ("**\\**",),
            set(FILES),
            set(),
            id="recursive_on_both_sides",
        ),
        pytest.param(
            ("**\\*.h",),
            {path for path in FILES if path.endswith(".h")},
            set(),
            id="a_leading_recursive_prefix",
        ),
        pytest.param(
            ("src/**\\a.c",),
            {"src/a.c", "src/x/a.c", "src/é/a.c"},
            {"src/a.c"},
            id="between_two_parts",
        ),
        pytest.param(
            ("!lib", "**\\**"),
            set(FILES),
            set(),
            id="the_windows_ci_case",
        ),
        pytest.param(("a\\ b.c",), {"a b.c"}, {"a b.c"}, id="an_escape_elsewhere"),
        pytest.param(("\\#a.c",), {"#a.c"}, {"#a.c"}, id="a_leading_escape"),
        pytest.param(("x\\**",), set(), set(), id="an_escaped_star_after_a_name"),
    ],
)
def test_a_backslash_next_to_a_double_star_separates_on_windows(
    patterns: tuple[str, ...], windows: set[str], elsewhere: set[str]
) -> None:
    """``globset`` asks ``std::path::is_separator`` whether a ``**`` stands between
    separators, so on Windows a ``\\`` after ``**`` separates path parts as ``/`` does
    (``**\\*.h`` is ``**/*.h``), while elsewhere it escapes the next character; every
    other ``\\`` escapes on every platform. Both readings, whatever platform runs this;
    the walk comparison above holds this platform's to the walk itself."""
    for globs in (IncludeGlobs, GitignoreGlobs):
        assert {
            path
            for path in FILES
            if globs(patterns, backslash_separates=True).selects(path)
        } == windows
        assert {
            path
            for path in FILES
            if globs(patterns, backslash_separates=False).selects(path)
        } == elsewhere


def test_this_platform_s_reading_is_the_default() -> None:
    """The readers read a ``\\`` next to ``**`` as this platform's walk does."""
    assert BACKSLASH_SEPARATES is (os.sep == "\\")
    assert IncludeGlobs(["**\\*.h"]).selects("x/util.h") is BACKSLASH_SEPARATES


def test_the_patterns_match_case_sensitively() -> None:
    """A pattern matches a name as written, as the walk's overrides do on every
    platform: ``src/**`` does not select ``SRC/a.c``, which only a case-sensitive file
    system can hold beside ``src/a.c``, so the walk above shows it on Linux alone."""
    assert not IncludeGlobs(["src/**"]).selects("SRC/a.c")
    assert IncludeGlobs(["SRC/**"]).selects("SRC/a.c")
    assert not GitignoreGlobs(["src/"]).selects("SRC/a.c")


# The two Doxygen keys read the same lines as ``.gitignore`` lines (``GitignoreGlobs``):
# the file is asked first, then each directory it lies in, nearest first, and the first
# one some pattern matches decides by its last matching pattern. No walk gives that
# verdict (the walk prunes a negated directory and matches no directory pattern against
# the files below it), so the expectations are written out, one rule each.

GITIGNORE_FILES = (
    "drivers/source/drv.c",
    "drivers/include/drv.h",
    "source/top.c",
    "src/a.c",
    "src/gen/b.c",
    "src/gen/x/c.c",
    "a.c",
    "build/keep.c",
    "build/out.c",
)

_ALL = frozenset(GITIGNORE_FILES)
_SRC = frozenset({"src/a.c", "src/gen/b.c", "src/gen/x/c.c"})

GITIGNORE_CASES: tuple[tuple[tuple[str, ...], frozenset[str], str], ...] = (
    (
        ("source/",),
        frozenset({"drivers/source/drv.c", "source/top.c"}),
        "a directory pattern without a middle slash selects every directory of that name, "
        "and everything below it (the acceptance trial's source/)",
    ),
    (
        ("source",),
        frozenset({"drivers/source/drv.c", "source/top.c"}),
        "a bare name matches a directory of that name at any depth too",
    ),
    (
        ("drivers/source/",),
        frozenset({"drivers/source/drv.c"}),
        "a pattern with a middle slash is anchored at src_dir, and selects below it",
    ),
    (
        ("/source/",),
        frozenset({"source/top.c"}),
        "a leading slash anchors the directory",
    ),
    (
        ("drivers/*",),
        frozenset({"drivers/source/drv.c", "drivers/include/drv.h"}),
        "`drivers/*` matches the directories in drivers, so the files below them too",
    ),
    (("src/",), _SRC, "everything below src"),
    (
        ("src/", "!src/gen/"),
        frozenset({"src/a.c"}),
        "the nearest matched directory decides: src/gen is negated, so nothing below it",
    ),
    (
        ("src/**", "!src/gen/"),
        _SRC,
        "a file's own match decides before its directories': src/** matches src/gen/b.c "
        "itself, so !src/gen/ does not leave it out",
    ),
    (
        ("src/**", "!src/gen/**"),
        frozenset({"src/a.c"}),
        "!src/gen/** matches the files below src/gen themselves, after src/**",
    ),
    (
        ("build/", "!build/keep.c"),
        frozenset({"build/out.c"}),
        "a file's own negation decides before its selected directory",
    ),
    (("*.c",), _ALL - {"drivers/include/drv.h"}, "a name pattern matches at any depth"),
    (("/a.c",), frozenset({"a.c"}), "anchored to src_dir"),
    (
        ("!src/",),
        _ALL - _SRC,
        "every pattern negated: a file nothing matches is selected, one below src is not",
    ),
    (("#src/**",), _ALL, "a comment selects nothing, so the list selects every file"),
    ((), _ALL, "an empty list selects every file"),
    (("lib/**",), frozenset(), "a list that matches no file selects none"),
)


@pytest.mark.parametrize(
    ("patterns", "expected"),
    [(patterns, expected) for patterns, expected, _ in GITIGNORE_CASES],
    ids=[why for _, _, why in GITIGNORE_CASES],
)
def test_the_doxygen_keys_read_their_globs_as_gitignore_lines(
    patterns: tuple[str, ...], expected: frozenset[str]
) -> None:
    """``rules[].files`` and ``implementation.files`` select a file when the file, or
    else the nearest directory it lies in that a pattern matches, is matched last by a
    pattern that is not negated (decision Y8: real ``.gitignore`` lines, so a directory
    pattern selects everything below it)."""
    globs = GitignoreGlobs(patterns)
    assert {path for path in GITIGNORE_FILES if globs.selects(path)} == expected


def test_the_include_reading_of_a_directory_pattern_is_unchanged() -> None:
    """``source_discover.include`` keeps the walk's reading, where a directory pattern
    selects no file below it: only the two Doxygen keys read ``.gitignore`` lines."""
    assert not any(IncludeGlobs(["source/"]).selects(path) for path in GITIGNORE_FILES)
    assert GitignoreGlobs(["source/"]).selects("drivers/source/drv.c")


def test_the_doxygen_reading_matches_bytes_too() -> None:
    """The Doxygen keys match a path's UTF-8 bytes, as ``include`` does: ``?`` takes one
    byte, so ``?.c`` selects ``a.c`` but not ``é.c`` (two bytes)."""
    globs = GitignoreGlobs(["?.c"])
    assert globs.selects("a.c")
    assert not globs.selects("é.c")
    assert GitignoreGlobs(["??.c"]).selects("é.c")
