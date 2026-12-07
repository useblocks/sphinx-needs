"""The serialized state of the places an unresolved include may appear.

This module is deliberately outside ``analyse.preproc``: the Sphinx extension has
to unpickle and test those states on an installation without the optional libclang
wheel.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Literal, TypeAlias

PENDING_MISSING_DIRECTORY: Literal["missing-directory"] = "missing-directory"
"""The state of a watched directory that did not exist when it was signed."""

PENDING_UNSETTLED_DIRECTORY: Literal["unsettled-directory"] = "unsettled-directory"
"""The state of a watched directory whose contents may have changed during the lookup."""

PENDING_FILE: Literal["file"] = "file"
"""The kind of a watch on the exact file path of an unresolved-include candidate."""

PENDING_DIRECTORY: Literal["directory"] = "directory"
"""The kind of a watch on a candidate's directory, used past the exact-path cap."""

PendingKind: TypeAlias = Literal["file", "directory"]
"""Which kind of place a pending key watches."""

PendingKey: TypeAlias = tuple[Path, PendingKind]
"""A watched place and its kind. The kind is part of the key because the same path
can be one parse's exact file candidate and another parse's watched directory; the
two watches mean different things and merging either one into the other can lose a
file appearing later."""

PendingValue: TypeAlias = (
    int | Literal["missing-directory", "unsettled-directory"] | None
)
"""One signed unresolved-include place: ``None`` for a file that was absent, a
directory's ``st_mtime_ns``, or one of the explicit directory states above."""


def pending_file_key(path: Path) -> PendingKey:
    """The key of an exact file-candidate watch on ``path``."""
    return (path.resolve(), PENDING_FILE)


def pending_directory_key(path: Path) -> PendingKey:
    """The key of a directory watch on ``path``."""
    return (path.resolve(), PENDING_DIRECTORY)


def less_trusted_pending_value(one: PendingValue, other: PendingValue) -> PendingValue:
    """The conservative merge of two states serialized for the same pending key.

    ``unsettled-directory`` never trusts a later build. A missing directory is kept
    over a timestamp: the directory's appearance since the missing state was signed
    must parse again once, while a missing directory still means no file the include
    could name is there. Two timestamps keep the earlier one, since a directory that
    changed between the two lookups cannot be fresh for both. Mixed malformed states
    fail safe as unsettled."""
    if one == other:
        return one
    if one == PENDING_UNSETTLED_DIRECTORY or other == PENDING_UNSETTLED_DIRECTORY:
        return PENDING_UNSETTLED_DIRECTORY
    if one == PENDING_MISSING_DIRECTORY or other == PENDING_MISSING_DIRECTORY:
        return PENDING_MISSING_DIRECTORY
    if isinstance(one, int) and isinstance(other, int):
        return min(one, other)
    return PENDING_UNSETTLED_DIRECTORY


def merge_pending(
    into: dict[PendingKey, PendingValue],
    incoming: Mapping[PendingKey, PendingValue]
    | Iterable[tuple[PendingKey, PendingValue]],
) -> None:
    """Merge ``incoming`` into ``into`` without dropping a watch.

    Keys carry their kind, so an exact file candidate and a watched directory at the
    same path both survive. For the same key the less trusted state wins
    (:func:`less_trusted_pending_value`), never whichever parse happened to write last.
    """
    items = incoming.items() if isinstance(incoming, Mapping) else incoming
    for key, signed in items:
        into[key] = (
            less_trusted_pending_value(into[key], signed) if key in into else signed
        )


def pending_value_holds(path: Path, signed: PendingValue) -> bool:
    """Whether the unresolved-include place ``signed`` records is unchanged at
    ``path``: a file candidate signed ``None`` still holds no file, a missing
    directory still is no directory, and a watched directory still carries its signed
    modification time. An unsettled directory never holds: its contents may already
    have changed while the lookup ran, so the next build parses again. An unknown
    state fails safe and never holds."""
    if signed is None:
        return not path.is_file()
    if signed == PENDING_MISSING_DIRECTORY:
        return not path.is_dir()
    if signed == PENDING_UNSETTLED_DIRECTORY:
        return False
    if not isinstance(signed, int):
        return False
    try:
        return path.is_dir() and path.stat().st_mtime_ns == signed
    except OSError:
        return False
