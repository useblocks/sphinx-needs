"""What the files of a git work tree say about it, read from the files alone.

The facts the writer's own entry of the draft needs.json ``"2a3"`` holds (its
``design/v2a3-draft.md`` rule 15, in ub-needs-exchange): the work tree the source
directory is in, its commit, its branch, whether it is shallow, where the source directory
sits in it, and the bytes of its ``config`` (whose ``origin`` url rule 16 reads, in
``ub_needs_exchange._origins``). **Never a ``git`` process**: a documentation build must
work where ``git`` is absent, and a process can hang on a credential helper or a hook; the
files give every fact but ``dirty``, which is not read. The environment (``GIT_DIR``,
``GIT_WORK_TREE``, ``GIT_COMMON_DIR``) is ignored, as the rule says.

Private, and reached by the unreleased ``"2a3"`` writer only. It imports nothing from
ub-needs-exchange. sphinx-codelinks keeps a reader of its own
(``sphinx_codelinks.analyse.utils``), which this one was written beside, not moved from.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_HEX_DIGITS = frozenset("0123456789abcdef")

#: What a ``HEAD`` holds before the name of the ref it points to.
_REF_PREFIX = "ref:"
_BRANCH_PREFIX = "refs/heads/"


@dataclass(frozen=True, slots=True)
class WorkTree:
    """What the files of the work tree of a directory say."""

    commit: str
    """The commit ``HEAD`` resolves to: 40 or 64 lowercase hex digits."""
    branch: str | None
    """The branch ``HEAD`` names (``ref: refs/heads/<name>``); ``None`` for a detached
    ``HEAD``, any other ref, and a name that is empty or ``HEAD``."""
    shallow: bool
    """Whether the common directory holds a file ``shallow``."""
    repo_path: str | None
    """The directory relative to the work tree, ``/``-separated; ``.`` for its root;
    ``None`` where that path is not UTF-8."""
    config: bytes | None
    """The bytes of the common directory's ``config``; ``None`` where it has none."""


@dataclass(frozen=True, slots=True)
class NoWorkTree:
    """No work tree, or one whose ``HEAD`` resolves to no commit."""

    reason: str | None = None
    """Why a work tree that was found gives no commit, where a reader should be told
    (a repository on the ``reftable`` ref backend); ``None`` otherwise."""


def read_work_tree(directory: str | os.PathLike[str]) -> WorkTree | NoWorkTree:
    """The work tree ``directory`` is in, as its files say.

    Found by walking up from the RESOLVED directory to the first directory holding
    ``.git`` -- a directory, or a file ``gitdir: <path>`` (a relative path resolved
    against the directory holding it) --; the common directory is the one named by
    ``<git dir>/commondir``, else the git directory. The walk stops at the first directory
    holding an entry ``.git`` of any kind (``os.path.lexists``: a symbolic link is an
    entry whether or not it leads anywhere); one that is neither a directory nor a
    regular file, symbolic links followed (a dangling link, a link loop, a FIFO or another
    special file), names no git directory. Where it stops it stops whatever ``.git`` gives:
    a ``.git`` that is neither, a file with no usable ``gitdir:`` (one naming nothing, one
    without ``gitdir:``, a linked work tree whose main repository moved) and a directory
    with no ``HEAD`` are no work tree, never the enclosing repository's: a wrong
    repository is worse than none. A ``HEAD`` that is a symbolic link
    (``os.path.islink``) gives no work tree, whatever it names, on every platform.
    ``commit`` is ``HEAD``: a sha, or ``ref: <ref>`` resolved
    as a file in the git directory, then in the common directory -- by its name as
    written, so ``refs/heads/main/`` or ``refs/heads/main/.`` names no file where ``main``
    is one -- then through the common directory's ``packed-refs``. A branch name that is
    not UTF-8 is no branch, and a ``repo_path`` that is not UTF-8 is none.

    It never raises for a directory that exists. An unreadable file or directory counts
    as absent: every existence or kind test is ``os.path.isdir`` / ``os.path.isfile`` /
    ``os.path.exists`` / ``os.path.lexists``, which answer ``False`` where ``stat`` (for
    ``lexists``, ``lstat``) fails (pathlib's ``is_dir``
    / ``is_file`` re-raise ``EACCES`` below Python 3.14), and a read that fails with an
    ``OSError`` is no such file (:func:`_read_bytes`). So a ``gitdir:`` under a directory
    that cannot be searched names no git directory, an unreadable ``refs/heads`` holds
    no loose ref, and an unreadable ``config`` gives a work tree with no ``config``; but
    a loose ref that is there and cannot be read gives no commit, as git. A relative
    ``gitdir:`` must name a directory as joined, before any resolution (``os.path.isdir``,
    so a missing directory or a file followed by ``..`` names none, on every Python),
    and one that cannot be resolved (a link loop, a NUL byte: ``resolve()`` raises
    ``RuntimeError`` below Python 3.13, ``ValueError``) names no git directory; a
    ``commondir`` that names no directory (:func:`_common_dir`) or is there and cannot
    be read names no common directory; either way, no work tree.
    """
    start = Path(directory).resolve()
    for candidate in (start, *start.parents):
        if not os.path.lexists(candidate / ".git"):
            continue
        git_dir = _git_dir(candidate)
        if git_dir is None:
            return NoWorkTree()
        common_dir = _common_dir(git_dir)
        if common_dir is None:
            return NoWorkTree()
        if os.path.islink(git_dir / "HEAD"):
            # a symbolic link: no repository, on every platform, whatever it names
            return NoWorkTree()
        head = _read_text(git_dir / "HEAD")
        if head is None:
            return NoWorkTree()
        head = head.strip()
        ref: str | None = None
        if head.startswith(_REF_PREFIX):
            ref = head[len(_REF_PREFIX) :].strip()
            commit = _resolve_ref(git_dir, common_dir, ref)
        else:
            commit = head
        if commit is None or not _is_commit(commit):
            if os.path.isdir(common_dir / "reftable"):
                return NoWorkTree(
                    "the repository keeps its refs in the reftable format, which is "
                    "not read: no commit, so no repository is written"
                )
            return NoWorkTree()
        branch = None
        if ref is not None and ref.startswith(_BRANCH_PREFIX):
            name = ref[len(_BRANCH_PREFIX) :]
            if name not in ("", "HEAD") and _is_utf8(name):
                branch = name
        relative = os.path.relpath(start, candidate)
        repo_path = "." if relative == os.curdir else Path(relative).as_posix()
        return WorkTree(
            commit=commit,
            branch=branch,
            shallow=os.path.isfile(common_dir / "shallow"),
            repo_path=repo_path if _is_utf8(repo_path) else None,
            config=_read_bytes(common_dir / "config"),
        )
    return NoWorkTree()


def _git_dir(directory: Path) -> Path | None:
    """The git directory of a work tree rooted at ``directory``, or ``None``."""
    dot_git = directory / ".git"
    if os.path.isdir(dot_git):
        return dot_git
    if os.path.isfile(dot_git):
        text = _read_text(dot_git)
        if text is not None and text.strip().startswith("gitdir:"):
            target = Path(text.strip()[len("gitdir:") :].strip())
            if not target.is_absolute():
                # as joined, before any resolution: never lexically through a missing
                # directory or a file followed by ".."
                if not os.path.isdir(directory / target):
                    return None
                try:
                    target = (directory / target).resolve()
                except (OSError, RuntimeError, ValueError):
                    return None
            if os.path.isdir(target):
                return target
    return None


def _common_dir(git_dir: Path) -> Path | None:
    """The repository's common directory: the one a linked work tree's ``commondir``
    names, else the git directory (a dangling ``commondir`` link is absent; a blank one
    names none). A relative path must name a directory as joined, before any
    resolution. ``None`` where ``commondir`` names no directory (it cannot be resolved,
    it is missing, it passes through a file, or through a missing directory or a file
    followed by ``..``, it lies under a directory that cannot be searched) or is there
    and cannot be read: no common
    directory, on every Python, whether the path is relative or absolute. A directory
    that is there but cannot itself be searched is still named: nothing in it is there."""
    path = git_dir / "commondir"
    text = _read_text(path)
    if text is None:
        return None if os.path.exists(path) else git_dir
    if not text.strip():
        return git_dir
    target = Path(text.strip())
    if not target.is_absolute():
        # as joined, before any resolution (as for a relative gitdir:)
        if not os.path.isdir(git_dir / target):
            return None
        try:
            target = (git_dir / target).resolve()
        except (OSError, RuntimeError, ValueError):
            return None
    return target if os.path.isdir(target) else None


def _resolve_ref(git_dir: Path, common_dir: Path, ref: str) -> str | None:
    """The sha ``ref`` names: its loose file in the git directory, then in the common
    directory, then its line in ``packed-refs``."""
    if not ref:
        return None
    name = _ref_file_name(ref)
    for base in (git_dir, common_dir):
        # joined as written: a Path would drop a trailing "/" or "/." from the name
        path = os.path.join(base, name)
        if os.path.isfile(path):
            text = _read_text(path)
            return None if text is None else text.strip()
    packed = _read_text(common_dir / "packed-refs")
    if packed is None:
        return None
    for line in packed.splitlines():
        if not line or line.startswith(("#", "^")):
            continue
        sha, _, packed_ref = line.partition(" ")
        if packed_ref.strip() == ref:
            return sha
    return None


def _is_commit(sha: str) -> bool:
    return len(sha) in (40, 64) and all(char in _HEX_DIGITS for char in sha)


def _is_utf8(text: str) -> bool:
    """Whether ``text`` was UTF-8 when read: :func:`_read_text` (and the file-system
    encoding, for a path) keeps a byte that is not as a lone surrogate, which no UTF-8
    (and no strict JSON reader) takes."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _read_text(path: str | Path) -> str | None:
    """A git file's text, an undecodable byte kept as a surrogate (a ref name is the bytes
    it was written with); ``None`` where it cannot be read."""
    data = _read_bytes(path)
    return None if data is None else data.decode("utf-8", "surrogateescape")


def _read_bytes(path: str | Path) -> bytes | None:
    """A file's bytes; ``None`` where it is no regular file or a read of it fails with
    any ``OSError`` (a permission refused, say). ``path`` is opened as given, never
    normalised."""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as file:
            return file.read()
    except OSError:
        return None


def _ref_file_name(ref: str) -> str:
    """The file name of the loose ref ``ref``: its own bytes, through the file-system
    encoding."""
    try:
        return os.fsdecode(ref.encode("utf-8", "surrogateescape"))
    except UnicodeDecodeError:
        return ref
