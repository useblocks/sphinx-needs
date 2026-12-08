"""The files a libclang parse looked for and did not find, as a record that goes stale
once one of them appears (#2584, the twin of useblocks/ubcode#4971).

clang reports an ``#include`` (or a ``-include`` / ``-imacros`` file) it cannot find as
``'<name>' file not found`` and goes on: the parse is made without the file, so the
macros it would define decide no ``#if`` arm. What the analysis keeps of such a parse is
every place where the compiler would have found the file, in its search order
(:mod:`.preproc.libclang_parser`, ``pending_of``): the record holds while none of them is
a file, and a build re-reads what was read from the parse as soon as one is.

Exact paths, while they number at most :data:`MAX_PATHS`: a build directory gains files
all the time, and a parse is read again only for the file it missed. Past that, the
directories they are in, with their modification times.

This module needs no libclang, so the records the Sphinx environment keeps (a scope's, a
config-only scan's, a header unit's) load without it.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

MAX_PATHS = 1024
"""The most paths one record keeps one by one: well above the dozen or so include
directories of a small board's entry, below the hundreds a vendor HAL can add, where
the directories are cheaper to keep (ubCode's ``Absent::MAX``)."""

TICK_NS = 2_000_000_000
"""How close (ns) to the start of the parse a directory's time may be before the
record cannot tell whether the parse saw a file created in it: 2 s, the coarsest common
file-system timestamp (FAT, HFS+; ubCode's ``Absent::TICK_MS``)."""

UNSETTLED = -1
"""The time recorded for a directory changed within :data:`TICK_NS` of the parse, or
after it began: one no directory has, so the record does not hold and the next build
parses again, and records a settled time."""


def mtime_ns(path: Path) -> int | None:
    """``path``'s ``st_mtime_ns``; ``None`` when it does not exist (or cannot be
    read)."""
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


def _directory_time(
    directory: Path, started_ns: int, mtime_of: Callable[[Path], int | None]
) -> int | None:
    """The time recorded for ``directory`` (:attr:`Pending.dirs`): ``None`` when it
    does not exist, :data:`UNSETTLED` when it changed within :data:`TICK_NS` of
    ``started_ns`` or later."""
    time = mtime_of(directory)
    if time is None or time < started_ns - TICK_NS:
        return time
    return UNSETTLED


@dataclass(frozen=True)
class Pending:
    """Where the files a parse (or an analysis, :meth:`merged`) did not find would have
    been found: stale once one of them is there (:meth:`holds`)."""

    paths: tuple[Path, ...] = ()
    """The paths where no file may appear, in the order the compiler looks them up,
    each once. Nothing is read of them when the record is made: each is a place the
    compiler looked and found nothing, so a file that appears there between its lookup
    and the record still makes the record stale."""
    dirs: tuple[tuple[Path, int | None], ...] = ()
    """Past :data:`MAX_PATHS` paths: the directories they are in, each once, in order,
    with its ``st_mtime_ns`` when the record was made, ``None`` for one that did not
    exist (stale only once it appears; an ancestor is never watched in its place),
    :data:`UNSETTLED` for one changed too close to the parse to be sure the parse saw
    it. Empty within the cap."""

    @classmethod
    def of(
        cls,
        candidates: Iterable[Path],
        started_ns: int,
        mtime_of: Callable[[Path], int | None] = mtime_ns,
    ) -> Pending:
        """The record of ``candidates``, in order, each once; past :data:`MAX_PATHS`,
        the directories they are in, each time read by ``mtime_of`` now, against
        ``started_ns``, a time no later than the start of the parse
        (:func:`_directory_time`)."""
        paths = tuple(dict.fromkeys(candidates))
        if len(paths) <= MAX_PATHS:
            return cls(paths=paths)
        directories = dict.fromkeys(path.parent for path in paths)
        return cls(
            dirs=tuple(
                (directory, _directory_time(directory, started_ns, mtime_of))
                for directory in directories
            )
        )

    @classmethod
    def merged(
        cls,
        records: Iterable[Pending],
        started_ns: int,
        mtime_of: Callable[[Path], int | None] = mtime_ns,
    ) -> Pending:
        """One record of ``records`` (every parse an analysis made or kept), never
        losing a watch: every path of each, in order, each once, and every directory,
        a directory recorded with two times as :data:`UNSETTLED`. Past
        :data:`MAX_PATHS` paths, the directories they are in take their place, each
        time read now against ``started_ns``, which must be no later than the start of
        every parse of the records and of every check that kept one of them (the
        analysis' start): a path of a kept record was absent when it was checked."""
        paths: dict[Path, None] = {}
        dirs: dict[Path, int | None] = {}

        def watch(directory: Path, time: int | None) -> None:
            if directory in dirs and dirs[directory] != time:
                time = UNSETTLED
            dirs[directory] = time

        for record in records:
            paths.update(dict.fromkeys(record.paths))
            for directory, time in record.dirs:
                watch(directory, time)
        if len(paths) > MAX_PATHS:
            for directory in dict.fromkeys(path.parent for path in paths):
                watch(directory, _directory_time(directory, started_ns, mtime_of))
            paths = {}
        return cls(paths=tuple(paths), dirs=tuple(dirs.items()))

    def holds(
        self,
        is_file: Callable[[Path], bool] = os.path.isfile,
        mtime_of: Callable[[Path], int | None] = mtime_ns,
    ) -> bool:
        """Whether the record still holds: no path of it is a file (``is_file``: clang
        takes a file only, never a directory of the include's name), and every
        directory of it has the time it had (``mtime_of``)."""
        return not any(is_file(path) for path in self.paths) and all(
            mtime_of(directory) == time for directory, time in self.dirs
        )


NOTHING = Pending()
"""The record of a parse that found every file, or of none: it always holds. The
default of every stored record's field."""
