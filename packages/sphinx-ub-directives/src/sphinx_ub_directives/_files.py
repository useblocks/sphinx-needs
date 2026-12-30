"""Which files a template's output may publish (contract §7.10).

An image, a figure and a download name a file that Sphinx COPIES into the site, and the name
may come from data. Output may name the files of its page's root: the source directory, or
the roots of the mount the page came from. This module holds the rule (:func:`leaves`) and
the search for a path the page's author wrote (:func:`stands_whole`).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Sequence

#: Whether the system is Windows, where no file's name holds a colon.
WINDOWS = os.name == "nt"

# --- the rule --------------------------------------------------------------------------

_DRIVE = re.compile(r"/?[A-Za-z]:")
_DRIVE_FURTHER_ON = re.compile(r"/[A-Za-z]:")


def names_file(target: str, *, image: bool) -> bool:
    """Whether a build reads ``target`` as a file's name: a ``://`` makes it a URL, and an
    image's ``data:`` holds the picture itself."""
    return "://" not in target and not (image and target.startswith("data:"))


def leaves_as_text(
    target: str,
    folder: str | os.PathLike[str],
    source: str | os.PathLike[str],
    roots: Iterable[str | os.PathLike[str]],
) -> bool:
    """Whether ``target``, folded as text, lies in none of ``roots``. The file system is
    never asked, and letters are compared with their case.

    :param target: The path as the page's node holds it; ``/`` and ``\\`` both separate.
    :param folder: The page's folder, which a relative target counts from.
    :param source: The source directory, which a leading ``/`` counts from.
    :param roots: The page's root: folders, and single files a mount allows by name.
    """
    target = target.replace("\\", "/")
    if target.startswith("//") or _DRIVE.match(target):
        return True
    return not _within(os.path.normpath(_joined(target, folder, source)), roots)


def leaves(
    target: str,
    folder: str | os.PathLike[str],
    source: str | os.PathLike[str],
    roots: Sequence[str | os.PathLike[str]],
    *,
    image: bool,
) -> bool:
    """Whether ``target`` names a file outside the page's root (the whole rule): as text
    (:func:`leaves_as_text`), or, with a ``..``, because the file the SYSTEM reaches is
    neither the one the folded text names nor really inside. A link the project placed in
    its root is part of it; ``link/../x`` is beside the link's target."""
    if not names_file(target, image=image):
        return False
    if leaves_as_text(target, folder, source, roots):
        return True
    target = target.replace("\\", "/")
    if WINDOWS and _DRIVE_FURTHER_ON.search(target):
        return True
    if ".." not in target.split("/"):
        return False
    path = _joined(target, folder, source)
    try:
        reached = os.path.realpath(path)
        if reached == os.path.realpath(os.path.normpath(path)):
            return False
        return not _within(reached, map(os.path.realpath, roots))
    except (OSError, ValueError):
        return True  # no system can look it up (a NUL)


def _joined(
    target: str, folder: str | os.PathLike[str], source: str | os.PathLike[str]
) -> str:
    base = os.fspath(source if target.startswith("/") else folder)
    return f"{base}/{target.lstrip('/')}"


def _within(path: str, roots: Iterable[str | os.PathLike[str]]) -> bool:
    folded = (os.path.normpath(root) for root in roots)
    return any(path == r or path.startswith(r.rstrip(os.sep) + os.sep) for r in folded)


def stands_whole(target: str, text: str) -> bool:
    """Whether ``target`` stands in ``text``, and not as a part of a longer path: before it
    the text's start, white space or one of `` ` " ' ( < [ { : ``, after it the text's end,
    white space or one of `` ` " ' ) > ] } # ``."""
    return bool(target) and bool(
        re.search(
            rf"(?<![^\s`\"'(<\[{{:]){re.escape(target)}(?![^\s`\"')>\]}}#])", text
        )
    )
