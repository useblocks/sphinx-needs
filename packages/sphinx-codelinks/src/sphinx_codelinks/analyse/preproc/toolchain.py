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
- the entry's words as written hold no response file (``@file``: GCC reads it, the
  engine cannot) and its arguments do not select other headers
  (:func:`selects_other_headers`: ``--specs``, ``-B``, ``-iwithprefix``);
- the compiler is named with a directory (:func:`compiler_path`: a bare name is never
  looked up on ``PATH``, so that the read does not depend on the environment);
- the resolved compiler is still a GNU driver carrying the triple (a launcher
  masquerading as the compiler, ``/usr/lib/ccache/arm-none-eabi-gcc -> ccache``, derives
  nothing) and a candidate holds ``include/stdio.h`` as a file (:func:`derive`; a
  file-system failure is "not accepted", never an exception);
- the loaded libclang reads a bare-metal sysroot's ``include`` for the triple, and not
  its ``usr/include`` (the EVIDENCE, :func:`.target.bare_metal_sysroot_by`, asked in
  memory; every failure is "no").

:func:`derive` reads the file system as it is now and nothing else, so the Sphinx
extension calls it again to see whether a derivation changed (a toolchain installed,
removed or moved: ``ScopeRecord.toolchains``).
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path

from sphinx_codelinks.analyse.preproc.builtin_headers import passes_next_argument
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


_SELECTS_OTHER_HEADERS = ("--specs", "-specs", "-B", "--prefix", "-iwithprefix")
"""The options with which GCC reads other C library headers than its default, measured
with two GCC 13.2 builds: ``--specs=nano.specs`` and ``--specs=picolibc.specs`` add
another C library's directory first, ``-B<prefix>`` (``--prefix``) adds
``<prefix>/include`` first, and ``-iwithprefix <dir>`` puts ``<iprefix><dir>`` on GCC's
system chain AHEAD of the C library, where clang puts it after a sysroot's.
``-iwithprefixbefore`` (searched before both in both) is not one."""

_SKIPS_A_VALUE = ("-isystem", "-isystem-after", "-iwithprefixbefore")
"""Options whose separate value is a directory, never an option of its own."""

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


def selects_other_headers(args: list[str]) -> bool:
    """Whether ``args``, an entry's arguments, carry ``--specs``, ``-B`` or
    ``-iwithprefix`` in any spelling (``--specs=f``, ``-specs=f``, ``-specs f``,
    ``--specs f``, ``-B<p>``, ``-B <p>``, ``--prefix=<p>``, ``--prefix <p>``,
    ``-iwithprefix<d>``, ``-iwithprefix <d>``): GCC then reads other headers than the
    toolchain's default C library first, and a derived sysroot would read the wrong one.
    An argument an option hands to another tool (``-Xclang -B``), ``-iwithprefixbefore``
    and the value of ``-isystem`` and ``-iwithprefixbefore`` are not read."""
    arguments = iter(args)
    for arg in arguments:
        if passes_next_argument(arg) or arg in _SKIPS_A_VALUE:
            next(arguments, None)
        elif arg.startswith("-iwithprefixbefore"):
            continue
        elif arg.startswith(_SELECTS_OTHER_HEADERS):
            return True
    return False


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
    in (:func:`.compile_db.target_of_compiler` lower-cases it)."""
    prefix = target_of_compiler(name)
    if prefix is None:
        return None
    return name.replace("\\", "/").rsplit("/", 1)[-1][: len(prefix)]


def _is_file(path: Path) -> bool:
    """Whether ``path`` is a file (a link followed); a file-system failure (an
    unreadable directory raises ``PermissionError`` on Python 3.11 to 3.13) is "no"."""
    try:
        return path.is_file()
    except OSError:
        return False


def derive(compiler: Path) -> str | None:
    """The sysroot the toolchain of ``compiler`` (a compiler's path, absolute) holds,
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
    for candidate in (top / written, top / "lib" / written):
        if _is_file(candidate / "include" / "stdio.h"):
            return str(candidate)
    return None


class Toolchains:
    """The derivations of one analysis: :func:`derive` memoised per compiler path, and
    the record of what each compiler the analysis derived for (or tried to) gave."""

    def __init__(self, evidence: Callable[[str], bool]) -> None:
        """:param evidence: Whether the loaded libclang reads a bare-metal sysroot for
        a triple (:func:`.target.bare_metal_sysroot_by`)."""
        self._evidence = evidence
        self._derived: dict[str, str | None] = {}

    def sysroot_for(
        self,
        word: str,
        directory: Path,
        args: list[str],
        triple: str,
        *,
        response_file: bool = False,
    ) -> str | None:
        """The sysroot derived for an entry whose compiler is ``word``, run in
        ``directory`` with ``args``, whose parse is for ``triple`` (the triple its
        compiler's name carries): every rule of the module docs, cheapest first;
        ``None`` when one fails.

        :param response_file: The entry's words as written hold an ``@file`` word
            (:attr:`.compile_db.DatabaseEntry.response_file`): GCC reads it, the engine
            cannot, and it can hold ``--specs``, ``-B`` or ``--sysroot``."""
        if (
            response_file
            or not bare_metal_name(triple)
            or not gnu_driver_name(word)
            or selects_other_headers(args)
        ):
            return None
        path = compiler_path(word, directory)
        if path is None:
            return None
        key = os.fspath(path)
        if key not in self._derived:
            self._derived[key] = derive(path)
        sysroot = self._derived[key]
        if sysroot is None or not self._evidence(triple):
            return None
        return sysroot

    def record(self) -> tuple[tuple[str, str | None], ...]:
        """Each compiler path the analysis read the file system for, with what
        :func:`derive` gave (``None``: nothing), sorted: the Sphinx extension derives
        each again in a later build, and a difference re-reads the document."""
        return tuple(sorted(self._derived.items()))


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
