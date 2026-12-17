"""A sysroot derived from the compiler's path: a bare-metal GNU toolchain's C library,
found beside the compiler a compilation-database entry names (the twin of ubCode's
``preproc/toolchain.rs``).

A GCC cross compiler finds its C library at a fixed place beside its own binary, which
it locates after resolving its symlinks. For a bare-metal GNU toolchain, with ``D`` the
directory of the resolved compiler and ``P`` the triple its name carries, as written:

1. ``D/../P`` (the Arm GNU toolchain; the Zephyr SDK and xPack are expected to match
   it, not measured), then
2. ``D/../lib/P`` (Debian and Ubuntu, whose ``include`` there is an update-alternatives
   link).

The first that holds ``include/stdio.h`` (symlinks followed) is the sysroot, spelled
``parent(D)/P`` or ``parent(D)/lib/P`` (``D`` resolved, the candidate not resolved
further). None: nothing derived. GCC's own ``lib/gcc/<triple>/<v>/include`` is never
one: clang's builtin headers must win over it.

:func:`.sysroot.give` uses a derived sysroot exactly where the ``[preprocessor] sysroot``
setting would be given, when the setting is unset (or ``""``), for an entry's own parse
whose target was decided from its compiler's name, and only when every rule of
:meth:`Toolchains.sysroot_for` holds, cheapest first:

- the target is a bare-metal one by NAME (:func:`bare_metal_name`: ``arm-none-eabi``,
  ``riscv64-unknown-elf``; not ``arm-none-linux-gnueabihf``, MinGW or WASI);
- the compiler is a GNU driver by name (:func:`gnu_driver_name`: ``gcc``, ``g++``,
  ``c++`` or ``cpp`` after the triple, with a version and ``.exe``; never a ``clang``
  driver, which reads ``<bin>/../lib/clang-runtimes/<triple>``, nor ``<triple>-cc``);
- the entry's words as the database writes them do not refuse it (:func:`refuses`,
  read when the database is loaded): every word before the compiler word is a known
  launcher (:func:`known_launchers`: ``ccache``, ``sccache``, ``distcc``), and no word
  after it, each judged on its own wherever it stands, selects other headers
  (:func:`selects_other_headers`: a response file, ``-specs`` in any spelling but
  ``--specs=NAME`` and ``-specs=NAME``, ``-B``, ``-iwithprefix``,
  ``-no-canonical-prefixes``, and every long option outside a short allow-list);
- the compiler is named with a directory (:func:`compiler_path`: a bare name is never
  looked up on ``PATH``, so that the read does not depend on the environment);
- the resolved compiler is still a GNU driver carrying the triple (a launcher
  masquerading as the compiler, ``/usr/lib/ccache/arm-none-eabi-gcc -> ccache``, derives
  nothing) and a candidate holds ``include/stdio.h`` as a file (:func:`derive`; a
  file-system failure is "not accepted", never an exception);
- the loaded libclang reads a bare-metal sysroot's ``include`` for the triple, and not
  its ``usr/include`` (the EVIDENCE, :func:`.target.bare_metal_sysroot_by`, asked in
  memory; every failure is "no");
- every spec word (``--specs=NAME``, ``-specs=NAME``: :func:`spec_words`) names a file
  of that toolchain that :func:`.specs.read_spec_file` accepts, at most one of them adds
  directories, and the word before each adding one may precede it
  (:func:`.specs.may_precede_an_adding_spec_word`): the derivation then carries the
  directories that file adds, searched first among the system directories.

:func:`derive` reads the file system as it is now and nothing else, so the Sphinx
extension calls it again to see whether a derivation changed (a toolchain installed,
removed or moved: ``ScopeRecord.toolchains``).
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sphinx_codelinks.analyse.preproc import specs as spec_files
from sphinx_codelinks.analyse.preproc.compile_db import target_of_compiler

_BARE_METAL_ENDINGS = ("eabi", "elf")
"""What the last component of a bare-metal triple starts with (``eabi``, ``eabihf``,
``elf``, ``elf32``)."""


def bare_metal_name(triple: str) -> bool:
    """The NAME rule: whether the last ``-``-separated component of ``triple`` (a
    compiler's name's prefix), lower-cased, starts with ``eabi`` or ``elf``.
    ``arm-none-eabi`` and ``riscv64-unknown-elf`` are; ``arm-none-linux-gnueabihf``
    (its last component is ``gnueabihf``), ``x86_64-w64-mingw32`` and ``wasm32-wasi``
    are not."""
    return triple.rsplit("-", 1)[-1].lower().startswith(_BARE_METAL_ENDINGS)


def in_scope(triple: str, evidence: Callable[[str], bool]) -> bool:
    """Whether a derived sysroot is for ``triple`` at all: the NAME rule
    (:func:`bare_metal_name`) AND the ``evidence`` of the loaded libclang
    (:func:`.target.bare_metal_sysroot_by`), asked only when the name passes."""
    return bare_metal_name(triple) and evidence(triple)


_SELECTS_OTHER_HEADERS = ("-specs", "-B", "-iwithprefix", "-no-canonical-prefixes")
"""The single-dash options with which GCC reads other C library headers than its
default, measured with two GCC 13.2 builds: ``-specs=nano.specs`` (and
``picolibc.specs``) adds another C library's directory first (a spec word,
``--specs=NAME`` or ``-specs=NAME``, is not judged here: :func:`spec_words` keeps it
for its file to decide), ``-B<prefix>`` adds
``<prefix>/include`` first, ``-iwithprefix <dir>`` puts ``<iprefix><dir>`` on GCC's
system chain AHEAD of the C library (clang puts it after a sysroot's), and with
``-no-canonical-prefixes`` GCC finds its directories from the compiler's path as
written, not from the resolved one a derivation reads. A word that starts with one of
them refuses; ``-iwithprefixbefore`` (searched before both in both) does not."""

_NOT_SELECTING = "-iwithprefixbefore"

_ALLOWED_LONG_OPTIONS = frozenset(
    {
        "--std",
        "--param",
        "--coverage",
        "--pedantic",
        "--pedantic-errors",
        "--sysroot",
        "--target",
    }
)
"""The long options an entry may carry and still derive, each exactly (with ``=value``
or its separate value). GCC reads any unique abbreviation of a long option
(``--spec nano.specs`` is ``--specs``) and has long aliases of most short ones
(``--include-with-prefix`` is ``-iwithprefix``), so the others cannot be listed: any
other ``--`` word derives nothing. ``--sysroot`` and ``--target`` end in the entry's own
system headers or target anyway; ``--`` itself is no option."""

_END_OF_OPTIONS = "--"
_WP = "-Wp,"

_LAUNCHERS = frozenset({"ccache", "sccache", "distcc"})
"""The compiler launchers that may stand before an entry's compiler word: each runs
the compiler with the words after it, as written. Any other word there (``env``, an
environment assignment such as ``CPATH=<dir>``, ``time``, a wrapper script, an input
file) can change what GCC reads, and derives nothing."""


def _word_selects_other_headers(word: str) -> bool:
    """Whether the one word ``word`` refuses: a response file (``@file``, which GCC
    expands and the engine cannot read), a long option outside
    :data:`_ALLOWED_LONG_OPTIONS`, or a word starting with one of
    :data:`_SELECTS_OTHER_HEADERS` other than ``-iwithprefixbefore``."""
    if word.startswith("@"):
        return True
    if word.startswith("--"):
        return (
            word != _END_OF_OPTIONS
            and word.split("=", 1)[0] not in _ALLOWED_LONG_OPTIONS
        )
    if word.startswith(_NOT_SELECTING):
        return False
    return word.startswith(_SELECTS_OTHER_HEADERS)


_GNU_DRIVERS = re.compile(r"(?:gcc|g\+\+|c\+\+|cpp)(?:-[0-9][0-9.]*)?")
"""What a GNU driver's installed name is after its triple: ``gcc``, ``g++``, ``c++`` or
``cpp``, optionally with a version (``-13``, ``-13.2.1``); ``.exe`` is removed first."""


def gnu_driver_name(name: str) -> bool:
    """Whether the compiler ``name`` (a program name or a path, ``/`` or ``\\``) is a
    GNU driver named for a target: a triple prefix
    (:func:`.compile_db.target_of_compiler`), then ``gcc``, ``g++``, ``c++`` or ``cpp``,
    optionally with a version and ``.exe`` (case-blind). A clang driver named for a
    target (``arm-none-eabi-clang``) reads ``<bin>/../lib/clang-runtimes/<triple>``,
    never the directories a GNU toolchain holds, and GCC installs no ``<triple>-cc``: no
    sysroot is derived for either."""
    prefix = target_of_compiler(name)
    if prefix is None:
        return False
    base = name.replace("\\", "/").rsplit("/", 1)[-1].lower().removesuffix(".exe")
    if not base.startswith(f"{prefix}-"):
        return False
    return _GNU_DRIVERS.fullmatch(base[len(prefix) + 1 :]) is not None


def selects_other_headers(words: list[str]) -> bool:
    """Whether the words of an entry AFTER its compiler word, as the database writes them
    (GCC saw those words, not the arguments the compile-command filter keeps), select
    other headers than the toolchain's default C library, so that a derived sysroot
    would read the wrong one.

    Every word is judged on its own by :func:`_word_selects_other_headers`, wherever it
    stands, also where it is another option's separate value (``-isystem -B``,
    ``-D @x.rsp``, ``-Xlinker -B``): which word is a value is GCC's grammar, and
    GCC expands a response file before it reads any option. The items of a ``-Wp,a,b``
    list (GCC splits it at each comma for its preprocessor) are judged the same way; a
    ``-Wa,`` or ``-Wl,`` list is one word. A spec word (``--specs=NAME``,
    ``-specs=NAME``, wherever it stands) is left to its file (:func:`spec_words`); one
    inside a ``-Wp,`` list is judged here, and refuses."""
    for word in words:
        if spec_files.spec_name(word) is not None:
            continue  # its file decides (:func:`spec_words`)
        if word.startswith(_WP):
            if any(map(_word_selects_other_headers, word[len(_WP) :].split(","))):
                return True
        elif _word_selects_other_headers(word):
            return True
    return False


def spec_words(argv: list[str], compiler: int | None) -> tuple[tuple[str, bool], ...]:
    """The spec words of an entry's words ``argv`` after its compiler word (index
    ``compiler``), as the database writes them: each one's NAME
    (:func:`.specs.spec_name`) and whether the word directly before it may precede a
    spec word whose file adds directories (:func:`.specs.may_precede_an_adding_spec_word`;
    the compiler word itself always may: it does not start with ``-``, since
    :func:`.compile_db.compiler_index` stops at the first word that does). Empty
    without a compiler word."""
    if compiler is None:
        return ()
    found: list[tuple[str, bool]] = []
    for index in range(compiler + 1, len(argv)):
        name = spec_files.spec_name(argv[index])
        if name is not None:
            before = argv[index - 1]
            found.append((name, spec_files.may_precede_an_adding_spec_word(before)))
    return tuple(found)


_ISYSROOT = "-isysroot"


def names_an_isysroot(argv: list[str], compiler: int | None) -> bool:
    """Whether an entry's words ``argv`` after its compiler word (index ``compiler``)
    give GCC's preprocessor an ``-isysroot``, which moves a spec file's ``=``
    directories (measured, Arm GNU 13.2): a word starting ``-isysroot`` (the value in
    the next word or joined, ``-isysroot=DIR`` included, and the word after
    ``-Xpreprocessor``), or an item of a ``-Wp,`` word starting so. ``--isysroot`` is
    not one: the driver refuses it."""
    if compiler is None:
        return False
    for word in argv[compiler + 1 :]:
        items = word[len(_WP) :].split(",") if word.startswith(_WP) else [word]
        if any(item.startswith(_ISYSROOT) for item in items):
            return True
    return False


def known_launchers(words: list[str]) -> bool:
    """Whether every word of an entry BEFORE its compiler word is a known compiler
    launcher (:data:`_LAUNCHERS`), named by its bare name or a path to it (``/`` or
    ``\\``), case-blind, a final ``.exe`` removed. No words: ``True``."""
    return all(
        word.replace("\\", "/").rsplit("/", 1)[-1].lower().removesuffix(".exe")
        in _LAUNCHERS
        for word in words
    )


def refuses(argv: list[str], compiler: int | None) -> bool:
    """Whether an entry's words ``argv``, as the database writes them, refuse a derived
    sysroot: no compiler word (``compiler``, its index), a word before it that is no
    known launcher (:func:`known_launchers`), or a word after it that selects other
    headers (:func:`selects_other_headers`)."""
    return (
        compiler is None
        or not known_launchers(argv[:compiler])
        or selects_other_headers(argv[compiler + 1 :])
    )


def compiler_path(word: str, directory: Path) -> Path | None:
    """The compiler ``word`` (as :func:`.compile_db.compiler_of` returns it) names, for
    an entry whose ``directory`` (resolved) it runs in: an absolute path as it is, a
    relative one with a directory separator (``/`` or ``\\``) joined to ``directory``,
    and ``None`` for a bare name (``arm-none-eabi-gcc``): ``PATH`` is never read."""
    path = Path(word)
    if path.is_absolute():
        return path
    if "/" in word or "\\" in word:
        return directory / word
    return None


def _prefix_as_written(name: str) -> str | None:
    """The triple prefix of a compiler's file ``name``, in the letter case it is written
    in (:func:`.compile_db.target_of_compiler` lower-cases it); ``None`` unless that
    spelling is ASCII and lower-cases to the prefix exactly. A character whose lower
    case is longer (U+0130) would make a slice by characters end in the wrong place,
    and one whose lower case is ASCII (U+212A, the Kelvin sign) would spell a directory
    no GCC installs: nothing is derived for either."""
    prefix = target_of_compiler(name)
    if prefix is None:
        return None
    written = name.replace("\\", "/").rsplit("/", 1)[-1][: len(prefix)]
    if not written.isascii() or written.lower() != prefix:
        return None
    return written


def _is_file(path: Path) -> bool:
    """Whether ``path`` is a file (a link followed); a file-system failure (an
    unreadable directory raises ``PermissionError`` on Python 3.11 to 3.13) is "no"."""
    try:
        return path.is_file()
    except OSError:
        return False


@dataclass(frozen=True)
class Toolchain:
    """A toolchain a sysroot is derived from (:func:`toolchain_of`)."""

    sysroot: str
    """The derived sysroot, spelled ``parent(D)/P`` or ``parent(D)/lib/P``."""
    top: str
    """``parent(D)``, ``D`` the resolved compiler's directory."""
    prefix: str
    """``P``, the triple prefix as the compiler's name writes it."""
    first: bool
    """The sysroot is candidate 1, ``parent(D)/P`` (the Arm GNU layout, whose GCC has
    its sysroot there), not candidate 2, ``parent(D)/lib/P`` (Debian's)."""


def derive(compiler: Path) -> str | None:
    """The sysroot :func:`toolchain_of` derives for ``compiler``, or ``None``."""
    found = toolchain_of(compiler)
    return found.sysroot if found is not None else None


def toolchain_of(compiler: Path) -> Toolchain | None:
    """The toolchain of ``compiler`` (a compiler's path, absolute) and the sysroot it holds,
    by the candidates of the module docs, as the file system is now; ``None`` when the
    compiler is no GNU driver's name (:func:`gnu_driver_name`), does not exist or cannot
    be resolved or read, when the resolved file is no GNU driver either or no longer
    carries the triple the written name carries (a launcher, a link to clang), or when
    no candidate holds ``include/stdio.h`` as a file. Never raises: every file-system
    failure is "not accepted"."""
    written = _prefix_as_written(compiler.name)
    if written is None or not gnu_driver_name(compiler.name):
        return None
    try:
        resolved = compiler.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return None
    if (
        not _is_file(resolved)
        or not gnu_driver_name(resolved.name)
        or target_of_compiler(resolved.name) != target_of_compiler(compiler.name)
    ):
        return None
    top = resolved.parent.parent
    for first, candidate in ((True, top / written), (False, top / "lib" / written)):
        if _is_file(candidate / "include" / "stdio.h"):
            return Toolchain(str(candidate), str(top), written, first)
    return None


Derivation = tuple[str, tuple[str, ...]]
"""A derived sysroot and the directories its entry's spec files add (each searched
first among the system directories, in order)."""

SpecRecord = tuple[tuple[Toolchain, str, spec_files.SpecRead | None], ...]
"""Each ``(toolchain, NAME)`` an analysis read a spec file for, with what
:func:`.specs.read_spec_file` gave (``None``: not accepted)."""


class Toolchains:
    """The derivations of one analysis: :func:`toolchain_of` memoised per compiler
    path, each spec file memoised per ``(toolchain, NAME)``, and the records of what
    each gave."""

    def __init__(self, evidence: Callable[[str], bool]) -> None:
        """:param evidence: Whether the loaded libclang reads a bare-metal sysroot for
        a triple (:func:`.target.bare_metal_sysroot_by`)."""
        self._evidence = evidence
        self._derived: dict[str, Toolchain | None] = {}
        self._specs: dict[tuple[Toolchain, str], spec_files.SpecRead | None] = {}

    def sysroot_for(
        self,
        word: str,
        directory: Path,
        triple: str,
        *,
        refused: bool = False,
    ) -> str | None:
        """The sysroot :meth:`derivation_for` derives for an entry without spec
        words."""
        derived = self.derivation_for(word, directory, triple, refused=refused)
        return derived[0] if derived is not None else None

    def derivation_for(
        self,
        word: str,
        directory: Path,
        triple: str,
        *,
        refused: bool = False,
        specs: tuple[tuple[str, bool], ...] = (),
        isysroot: bool = False,
    ) -> Derivation | None:
        """The sysroot derived for an entry whose compiler is ``word``, run in
        ``directory``, whose parse is for ``triple`` (the triple its compiler's name
        carries), and the directories its spec files add: every rule of the module
        docs, cheapest first; ``None`` when one fails.

        :param refused: The entry's words as the database writes them refuse a derived
            sysroot (:func:`refuses`, kept by the loader as
            :attr:`.compile_db.DatabaseEntry.derivation_refused`).
        :param specs: The entry's spec words (:func:`spec_words`, kept as
            :attr:`.compile_db.DatabaseEntry.specs`); read only once a sysroot would
            be derived without them.
        :param isysroot: The entry gives its preprocessor an ``-isysroot``
            (:func:`names_an_isysroot`, kept as
            :attr:`.compile_db.DatabaseEntry.isysroot`): a spec file adding an ``=``
            directory is then not accepted, since that moves it."""
        if refused or not bare_metal_name(triple) or not gnu_driver_name(word):
            return None
        path = compiler_path(word, directory)
        if path is None:
            return None
        key = os.fspath(path)
        if key not in self._derived:
            self._derived[key] = toolchain_of(path)
        found = self._derived[key]
        if found is None or not self._evidence(triple):
            return None
        if specs and not spec_files.reads_spec_files(found.prefix):
            return None
        added: tuple[str, ...] = ()
        adding: set[str] = set()
        read: list[tuple[str, spec_files.SpecRead]] = []
        headers: frozenset[str] = frozenset()
        for name, may_add in specs:
            spec = self._spec(found, name)
            if spec is None:
                return None
            if spec.adds:
                if not may_add or (isysroot and spec.sysroot_relative):
                    return None
                adding.add(name)
                added = spec.adds
                headers = spec.headers
            read.append((name, spec))
        if len(adding) > 1:
            return None
        # one namespace per entry: no other spec file names the adding file's two names
        if any(name not in adding and spec.names & headers for name, spec in read):
            return None
        return found.sysroot, added

    def _spec(self, found: Toolchain, name: str) -> spec_files.SpecRead | None:
        key = (found, name)
        if key not in self._specs:
            self._specs[key] = spec_files.read_spec_file(found, name)
        return self._specs[key]

    def record(self) -> tuple[tuple[str, str | None], ...]:
        """Each compiler path the analysis read the file system for, with what
        :func:`derive` gave (``None``: nothing), sorted: the Sphinx extension derives
        each again in a later build, and a difference re-reads the document."""
        return tuple(
            sorted(
                (compiler, found.sysroot if found is not None else None)
                for compiler, found in self._derived.items()
            )
        )

    def spec_record(self) -> SpecRecord:
        """Each ``(toolchain, NAME)`` the analysis read a spec file for, with what it
        gave, sorted: the Sphinx extension reads each again in a later build
        (:func:`specs_changed`)."""
        return tuple(
            sorted(
                ((found, name, given) for (found, name), given in self._specs.items()),
                key=lambda row: (row[0].sysroot, row[0].top, row[0].prefix, row[1]),
            )
        )


def changed(
    record: tuple[tuple[str, str | None], ...], memo: dict[str, str | None]
) -> bool:
    """Whether a derivation of ``record`` (:meth:`Toolchains.record`) gives another
    answer now; ``memo`` keeps each compiler's answer for the caller's checks."""
    for compiler, sysroot in record:
        if compiler not in memo:
            memo[compiler] = derive(Path(compiler))
        if memo[compiler] != sysroot:
            return True
    return False


def specs_changed(
    record: SpecRecord, memo: dict[tuple[Toolchain, str], spec_files.SpecRead | None]
) -> bool:
    """Whether a spec file of ``record`` (:meth:`Toolchains.spec_record`) gives another
    answer now; ``memo`` keeps each ``(toolchain, NAME)``'s answer for the caller's
    checks. Never raises."""
    for found, name, given in record:
        key = (found, name)
        if key not in memo:
            memo[key] = spec_files.read_spec_file(found, name)
        if memo[key] != given:
            return True
    return False
