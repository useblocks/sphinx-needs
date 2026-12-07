"""The serialized state of the places an unresolved include may appear.

This module is deliberately outside ``analyse.preproc``: the Sphinx extension has
to unpickle and test those states on an installation without the optional libclang
wheel.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, TypeAlias

PENDING_MISSING_DIRECTORY: Literal["missing-directory"] = "missing-directory"
"""The state of a watched directory that did not exist when it was signed."""

PENDING_UNSETTLED_DIRECTORY: Literal["unsettled-directory"] = "unsettled-directory"
"""The state of a watched directory whose contents may have changed during the lookup."""

PendingValue: TypeAlias = (
    int | Literal["missing-directory", "unsettled-directory"] | None
)
"""One signed unresolved-include place: ``None`` for a file that was absent, a
directory's ``st_mtime_ns``, or one of the explicit directory states above."""


def pending_value_holds(path: Path, signed: PendingValue) -> bool:
    """Whether the unresolved-include place ``signed`` records is unchanged at
    ``path``: a file candidate signed ``None`` still holds no file, a missing
    directory still does not exist, and a watched directory still carries its signed
    modification time. An unsettled directory never holds: its contents may already
    have changed while the lookup ran, so the next build parses again. An unknown
    state fails safe and never holds."""
    if signed is None:
        return not path.is_file()
    if signed == PENDING_MISSING_DIRECTORY:
        return not path.exists()
    if signed == PENDING_UNSETTLED_DIRECTORY:
        return False
    if not isinstance(signed, int):
        return False
    try:
        return path.stat().st_mtime_ns == signed
    except OSError:
        return False
