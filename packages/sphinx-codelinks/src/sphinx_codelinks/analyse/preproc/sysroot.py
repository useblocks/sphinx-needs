"""A cross build's system headers: the ``[preprocessor] sysroot`` setting (the twin of
useblocks/ubcode#5207, part of useblocks/ubcode#4870).

A GCC cross compiler finds its C library's headers itself: ``arm-none-eabi-gcc`` reads
newlib's ``<stdio.h>`` from its own installation, and the compilation database says
nothing of where. libclang, reading the same entry for the target its compiler's name
carries (:mod:`.target`), has no such installation: clang's bare-metal driver looks under
a sysroot it derives from its own location, which libclang does not have, and a Linux
target falls back to the machine's own ``/usr/include``. So a bare-metal target's
``<stdio.h>`` is not found, a Linux target's is the machine's own (the wrong C library),
and an ``#if`` on what it defines (``__NEWLIB__``, ``_PICOLIBC__``) takes the arm the
build does not compile.

The setting names the directory, and :func:`give` inserts it as ``--sysroot=<dir>`` into
a parse when both hold:

1. the parse is read for a target the build (or the ``target`` setting) declares, and
   that target is not the machine the analysis runs on: an entry's own ``--target``, its
   compiler's name's, or the setting's, and not one libclang reads as the triple it reads
   with no ``--target`` at all (:func:`.target.host_by`: ``x86_64-linux-gnu-gcc`` on an
   x86-64 Linux machine);
2. the parse's own arguments neither replace nor remove its implicit system directories
   (:func:`own_system_headers`): ``--sysroot``, ``-nostdinc``
   (``--no-standard-includes``) or ``-nostdlibinc``, in every spelling clang's driver
   takes, and ``-isysroot``, unless libclang reads the system headers of a
   ``--sysroot`` given beside it for the parse's target
   (:func:`.target.reads_the_sysroot_beside_isysroot_by`, asked of libclang: with
   18.1.1 it does for ``arm-none-eabi``, ``aarch64-none-elf``, ``riscv64-unknown-elf``,
   Linux with the GNU and musl environments, MinGW, FreeBSD and a glibc Linux
   machine's own, and does not for macOS, iOS, DriverKit, Cygwin, generic ELF, PS4,
   PS5 or MSVC). An entry's ``-isystem`` does
   neither: GCC searches it first and still searches its own C library after it, so the
   setting is inserted beside it, and the entry's directory still wins (it is searched
   before the sysroot's). Where libclang reads the setting beside an ``-isysroot``, the
   ``-isysroot`` does neither either: GCC keeps reading its own C library first, the
   ``-isysroot`` directory moving its ``=``-prefixed directories, and libclang finds no
   C library in it, so the setting is inserted beside it and the entry's ``-isysroot``
   is kept as written (it still rules the ``=`` prefix). Without the setting such an
   entry names no sysroot (:attr:`SysrootSource.none`). A target the probe cannot
   answer for (a parse that fails or is refused) keeps the entry's ``-isysroot`` its
   own. The setting never overrides an entry's own.

Where the setting would be inserted and is unset, :func:`give` inserts in its place the
sysroot derived from the compiler's path of an entry whose target was decided from that
compiler's name (:mod:`.toolchain`, :attr:`SysrootSource.compiler`): the entry's own
system headers first, then the setting, then the derived sysroot, then none.

It is inserted where the engine's own ``--target=`` is (after the ``-working-directory=``
an entry's arguments start with, else first), before every argument of the entry's own,
so that a pass-through option the entry leaves without its value does not take it. A
parse with no setting is the parse it was before the setting existed, argument for
argument (but for a derived sysroot).

Every parse takes it by this rule: an entry's own (and so a header read through the
entries that include it, in their parses), and the ``[preprocessor]`` table's, for a
header no entry includes and a file no entry applies to, whose target is the ``target``
setting's or the host's. A parse made again without its declared target
(:attr:`.target.NotRead.target_refused`) is made without the sysroot inserted for it too;
one made again without the entry's CPU flags keeps it (:func:`.target.again`).
"""

from __future__ import annotations

import enum
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from sphinx_codelinks.analyse.preproc.builtin_headers import passes_next_argument
from sphinx_codelinks.analyse.preproc.compile_db import WORKING_DIRECTORY_FLAG

if TYPE_CHECKING:
    from sphinx_codelinks.analyse.preproc.target import Decision


class SysrootSource(enum.StrEnum):
    """Where a parse's system headers were chosen, as ubCode's report spells it
    (``sysroot_source``)."""

    entry = "entry"
    """The entry names its own system headers (:func:`own_system_headers`)."""
    setting = "setting"
    """The ``[preprocessor] sysroot`` setting, inserted (:func:`give`)."""
    compiler = "compiler"
    """Derived from the entry's compiler's path, inserted where the setting would be
    when it is unset (:func:`give`, :mod:`.toolchain`)."""
    none = "none"
    """Neither: libclang's own search for the parse's target."""


@dataclass(frozen=True)
class Sysroot:
    """The system headers a parse was given (:func:`give`)."""

    source: SysrootSource = SysrootSource.none
    """Where they were chosen."""
    dir: str | None = None
    """The sysroot directory: the setting's or the derived one as inserted, or the
    entry's own ``--sysroot``, else its ``-isysroot`` where that is its own, as written; ``None``
    for an entry that excludes the system headers, and for
    :attr:`SysrootSource.none`."""
    inserted: str | None = None
    """The argument :func:`give` inserted into the parse's arguments
    (``--sysroot=<dir>``), kept when a parse made again without the declared target
    drops it (:meth:`dropped`: its source is then :attr:`SysrootSource.none`), so that a
    warning listing the entry's arguments as first decided leaves it out."""
    added: tuple[str, ...] = ()
    """The arguments :func:`give` inserted right after :attr:`inserted` for the
    directories a derived sysroot's spec files add (``-isystem<dir>`` each), kept and
    dropped with it."""

    def dropped(self) -> Sysroot:
        """The same parse without the arguments :func:`give` inserted: no sysroot, the
        arguments remembered (:attr:`inserted`, :attr:`added`)."""
        return Sysroot(inserted=self.inserted, added=self.added)


NONE = Sysroot()
"""No sysroot given, none chosen by the entry."""


def own_system_headers(args: list[str], *, isysroot: bool = True) -> Sysroot | None:
    """Whether ``args``, a parse's own arguments, replace or remove its implicit system
    directories, as clang's driver reads them: an :attr:`SysrootSource.entry` sysroot,
    with the directory they name (the last ``--sysroot``, else the last ``-isysroot``;
    ``None`` for an exclusion alone); ``None`` when they do neither.
    ``-isystem`` (joined, separate, ``-isystem-after``) adds a directory before (after)
    the implicit ones and removes none, so it is not one; its separate value is skipped,
    not read as a flag. An argument an option hands to another tool (``-Xclang
    --sysroot=d``, :func:`.builtin_headers.passes_next_argument`) is not read.

    :param isysroot: ``-isysroot`` is one of the flags (libclang does not read the
        setting beside it for the parse's target,
        :func:`.target.reads_the_sysroot_beside_isysroot_by`); when not, it is skipped
        as ``-isystem`` is, and names neither a sysroot nor the entry's system
        headers."""
    isysroot_names = isysroot
    named = False
    sysroot: str | None = None
    isysroot_dir: str | None = None
    arguments = iter(args)
    for arg in arguments:
        if passes_next_argument(arg):
            next(arguments, None)
        elif arg == "--sysroot":
            named = True
            sysroot = next(arguments, sysroot)
        elif arg.startswith("--sysroot="):
            named = True
            sysroot = arg.removeprefix("--sysroot=")
        elif arg == "-isysroot":
            value = next(arguments, None)
            if isysroot_names:
                named = True
                isysroot_dir = value if value is not None else isysroot_dir
        elif arg.startswith("-isysroot"):
            if isysroot_names:
                named = True
                isysroot_dir = arg.removeprefix("-isysroot")
        elif arg in ("-isystem", "-isystem-after"):
            next(arguments, None)
        elif arg in ("-nostdinc", "--no-standard-includes", "-nostdlibinc"):
            named = True
    if not named:
        return None
    return Sysroot(
        SysrootSource.entry, sysroot if sysroot is not None else isysroot_dir, None
    )


def give(
    args: list[str],
    decision: Decision,
    *,
    entry: bool,
    setting: Path | None,
    host: Callable[[str], bool],
    sysroot_read: Callable[[str | None], bool],
    toolchain: Callable[[list[str], str], tuple[str, tuple[str, ...]] | None]
    | None = None,
) -> tuple[list[str], Decision]:
    """``args``, a parse's own arguments with its target decided (``decision``), with
    the ``setting``'s sysroot inserted when the rule of the module docs holds, and the
    decision with the sysroot the parse is given (:attr:`.target.Decision.sysroot`).

    :param entry: ``args`` are an entry's (whose own system headers are read), not the
        ``[preprocessor]`` table's.
    :param setting: The ``[preprocessor] sysroot`` setting; ``None`` is unset.
    :param host: Whether a declared triple is the machine the analysis runs on
        (:func:`.target.host_by`); asked only with a setting or a ``toolchain`` to ask,
        so a run without either probes no triple.
    :param sysroot_read: Whether libclang reads the system headers of a ``--sysroot``
        given beside an ``-isysroot`` for the parse's target, its declared triple or
        ``None`` (no ``--target``)
        (:func:`.target.reads_the_sysroot_beside_isysroot_by`); asked only of an entry
        whose ``-isysroot`` changes what its arguments name, so an entry without one
        probes nothing.
    :param toolchain: The sysroot derived from the entry's compiler's path for its
        arguments and its declared triple, with the directories its spec files add,
        or ``None`` (:meth:`.toolchain.Toolchains.derivation_for`); asked only, with no
        setting, of an entry's parse whose target was decided from its compiler's
        name (:attr:`.target.TargetSource.compiler_name`) and is not the machine's
        own. Its directory is inserted as the setting's would be, reported
        :attr:`SysrootSource.compiler`, and each added directory right after it as
        ``-isystem<dir>``: before every argument of the entry's own, so that it is
        searched after the entry's ``-I`` directories and before its ``-isystem``
        ones and the sysroot's, as GCC searches it.
    """
    if entry:
        own = own_system_headers(args)
        if own is not None:
            # an -isysroot stops being the entry's own where libclang reads the
            # setting beside it
            without = own_system_headers(args, isysroot=False)
            if without != own and sysroot_read(decision.declared):
                own = without
        if own is not None:
            return args, replace(decision, sysroot=own)
    triple = decision.declared
    if triple is None:
        return args, decision
    added: tuple[str, ...] = ()
    if setting is not None:
        if host(triple):
            return args, decision
        spelled, source = str(setting), SysrootSource.setting
    else:
        from sphinx_codelinks.analyse.preproc.target import TargetSource

        if (
            not entry
            or toolchain is None
            or decision.source is not TargetSource.compiler_name
            or host(triple)
        ):
            return args, decision
        derived = toolchain(args, triple)
        if derived is None:
            return args, decision
        spelled, directories = derived
        source = SysrootSource.compiler
        added = tuple(f"-isystem{directory}" for directory in directories)
    inserted = f"--sysroot={spelled}"
    at = 1 if args and args[0].startswith(WORKING_DIRECTORY_FLAG) else 0
    return [*args[:at], inserted, *added, *args[at:]], replace(
        decision,
        sysroot=Sysroot(source, spelled, inserted, added),
    )
