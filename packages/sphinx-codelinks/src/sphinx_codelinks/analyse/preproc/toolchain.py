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
- the entry's arguments do not select other headers (:func:`selects_other_headers`:
  ``--specs``, ``-B``);
- the compiler is named with a directory (:func:`compiler_path`: a bare name is never
  looked up on ``PATH``, so that the read does not depend on the environment);
- the resolved compiler still carries the triple (a launcher masquerading as the
  compiler, ``/usr/lib/ccache/arm-none-eabi-gcc -> ccache``, derives nothing) and a
  candidate holds ``include/stdio.h`` (:func:`derive`);
- the loaded libclang reads a bare-metal sysroot's ``include`` for the triple, and not
  its ``usr/include`` (the EVIDENCE, :func:`.target.bare_metal_sysroot_by`, asked in
  memory; every failure is "no").

:func:`derive` reads the file system as it is now and nothing else, so the Sphinx
extension calls it again to see whether a derivation changed (a toolchain installed,
removed or moved: ``ScopeRecord.toolchains``).
"""

from __future__ import annotations

import os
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


_SELECTS_OTHER_HEADERS = ("--specs", "-specs", "-B", "--prefix")
"""The options with which GCC reads other C library headers than its default:
``--specs=nano.specs`` and ``--specs=picolibc.specs`` add another C library's directory
first, and ``-B<prefix>`` (``--prefix``) adds ``<prefix>/include`` first (measured with
two GCC 13.2 builds)."""


def selects_other_headers(args: list[str]) -> bool:
    """Whether ``args``, an entry's arguments, carry ``--specs`` or ``-B`` in any
    spelling (``--specs=f``, ``-specs=f``, ``-specs f``, ``--specs f``, ``-B<p>``,
    ``-B <p>``, ``--prefix=<p>``, ``--prefix <p>``): GCC then reads other headers than
    the toolchain's default C library, and a derived sysroot would read the wrong one.
    An argument an option hands to another tool (``-Xclang -B``) and the value of
    ``-isystem`` are not read."""
    arguments = iter(args)
    for arg in arguments:
        if passes_next_argument(arg) or arg in ("-isystem", "-isystem-after"):
            next(arguments, None)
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


def derive(compiler: Path) -> str | None:
    """The sysroot the toolchain of ``compiler`` (a compiler's path, absolute) holds,
    by the candidates of the module docs, as the file system is now; ``None`` when the
    compiler does not exist or cannot be resolved, when the resolved file's name no
    longer carries the triple the written name carries (a launcher), or when no
    candidate holds ``include/stdio.h``."""
    written = _prefix_as_written(compiler.name)
    if written is None:
        return None
    try:
        resolved = compiler.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not resolved.is_file() or target_of_compiler(resolved.name) != (
        target_of_compiler(compiler.name)
    ):
        return None
    top = resolved.parent.parent
    for candidate in (top / written, top / "lib" / written):
        if (candidate / "include" / "stdio.h").is_file():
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
        self, word: str, directory: Path, args: list[str], triple: str
    ) -> str | None:
        """The sysroot derived for an entry whose compiler is ``word``, run in
        ``directory`` with ``args``, whose parse is for ``triple`` (the triple its
        compiler's name carries): every rule of the module docs, cheapest first;
        ``None`` when one fails."""
        if not bare_metal_name(triple) or selects_other_headers(args):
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
