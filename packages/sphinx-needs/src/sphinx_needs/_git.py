"""What the files of a git work tree say about it, read from the files alone.

The facts the writer's own entry of the draft needs.json ``"2a3"`` holds (its
``design/v2a3-draft.md`` rule 15, in ub-needs-exchange): the work tree the source
directory is in, its commit, its branch, whether it is shallow, where the source directory
sits in it, and its ``origin`` remote's url (rule 16). **Never a ``git`` process**: a
documentation build must work where ``git`` is absent, and a process can hang on a
credential helper or a hook; the files give every fact but ``dirty``, which is not read.
The environment (``GIT_DIR``, ``GIT_WORK_TREE``, ``GIT_COMMON_DIR``) is ignored, as the
rule says.

**The one rule** (rule 15): the reader does not mirror git's corner cases; anything
unusual gives NO repository, the same on every platform and git version, because a wrong
repository is worse than none. Every file-system test is one of three calls -- ``lstat``,
``stat`` (links followed) and ``read`` -- and each failure of one is either **absent**
(``FileNotFoundError``, ``NotADirectoryError``) or an **error** (anything else, which gives
no repository). No call that answers a boolean (``os.path.isdir`` and the like, which turn
an error into "not there") is made. Every file read is first tested by ``stat`` and must be
a REGULAR file, so that a FIFO or a device is never opened. Two more calls: the start is
resolved strictly (``os.path.realpath(..., strict=True)``), after its text is tested for a
``..`` segment, and the directories between the work tree's root and the start are listed,
to spell ``repo_path`` as the file system stores it. A branch name ``HEAD`` gives is
followed only where it cannot leave the ref directory, and ``packed-refs`` naming it twice
is no repository.

Beside the source directory's work tree, :class:`FileTrees` finds the one each FILE is in
(rule 29), by the same walk, and spells the file's path below its root (rule 30.2) as
``repo_path`` is spelled.

Read only where the project asks for git facts (``needs_json_origin``'s ``git = true``).

Private, and reached by the unreleased ``"2a3"`` writer only, which imports this module
inside its ``"2a3"`` branch: the configuration's grammar is ub-needs-exchange's private
``_origins`` (rule 16), so that both readers of a ``config`` file are one. ``_origins`` is
imported inside the one function that needs it, never at this module's import: a released
ub-needs-exchange has no ``_origins``, and a release imports every module of sphinx-needs
against the released packages. sphinx-codelinks keeps a reader of its own
(``sphinx_codelinks.analyse.utils``), which this one was written beside, not moved from.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

_HEX_DIGITS = frozenset("0123456789abcdef")

#: What a ``HEAD`` holds before the name of the ref it points to.
_REF_PREFIX = "ref:"
_BRANCH_PREFIX = "refs/heads/"

#: What a ``.git`` file must start with: ``gitdir:`` and ONE space, as git reads it.
_GITDIR = b"gitdir: "

#: What is dropped from the END of a ``.git`` file and a ``commondir`` before the rest
#: is read as a path, byte for byte: every LF and CR, as git drops them, and nothing
#: else (a blank at either end is part of the path).
_LINE_ENDS = b"\r\n"

#: What is dropped from the END of a ``HEAD`` and a loose ref before they are read:
#: space, tab, CR and LF (git's own white space). Nothing is dropped at the start of a
#: ``.git`` file, a ``commondir``, a ``HEAD``, a loose ref or ``packed-refs``.
_TRAILING_BLANKS = b" \t\r\n"


@dataclass(frozen=True, slots=True)
class WorkTree:
    """What the files of the work tree of a directory say."""

    commit: str
    """The commit ``HEAD`` resolves to: 40 or 64 lowercase hex digits."""
    branch: str | None
    """The branch ``HEAD`` names (``ref: refs/heads/<name>``); ``None`` for a detached
    ``HEAD`` and for the name ``HEAD``."""
    shallow: bool
    """Whether the common directory holds a file ``shallow``."""
    repo_path: str | None
    """The directory relative to the work tree, ``/``-separated, each segment spelled as
    its parent directory lists it; ``.`` for its root; ``None`` where that path is not
    UTF-8."""
    config: bytes | None
    """The bytes of the common directory's ``config``; ``None`` where it has none."""
    origin_url: str | None = None
    """The url of the remote ``origin`` (rule 16), read from the common ``config`` and
    then ``config.worktree`` where the work-tree configuration selects it; ``None``
    where there is none or rule 16.9 leaves it out."""
    origin_dropped: str | None = None
    """The cause rule 16.9 hands: ``"include"`` (a file of the configuration includes
    another, which may hold the remote, whether or not there is a url) or
    ``"insteadOf"`` (an ``insteadOf`` value is a prefix of the url); ``None``
    otherwise."""
    origin_url_read: str | None = None
    """The url rule 16 reads, before rule 16.9: :attr:`origin_url` where nothing is left
    out, the url left out where 16.9 leaves one out; ``None`` where rule 16 gives none
    (none, or one that is not UTF-8)."""

    def facts(self) -> dict[str, str | bool]:
        """What the files say of the repository, as ub-needs-exchange's ``_origins`` takes
        it (``own_entry``'s ``read`` but for ``repo_path``, a hop's ``found``): the url is
        rule 16's, BEFORE rule 16.9, beside the cause that rule hands, since ``_origins``
        writes no url it leaves out."""
        facts: dict[str, str | bool] = {"commit": self.commit, "shallow": self.shallow}
        if self.branch is not None:
            facts["branch"] = self.branch
        if self.origin_url_read is not None:
            facts["origin_url"] = self.origin_url_read
        if self.origin_dropped is not None:
            facts["origin_dropped"] = self.origin_dropped
        return facts


@dataclass(frozen=True, slots=True)
class NoWorkTree:
    """No work tree, or one whose ``HEAD`` resolves to no commit."""

    reason: str | None = None
    """Why a work tree that was found gives no commit, where a reader should be told
    (a repository on the ``reftable`` ref backend); ``None`` otherwise."""


class _Files:
    """The calls the reader makes on the file system, each taking a path as a string.
    :func:`_read_work_tree_where` takes another instance, so that a test can stand a
    failure, a link, a device or a listing in where the platform cannot make one (a
    path that cannot be examined as root, a link on Windows without the privilege, a
    second file system, a case-insensitive directory)."""

    def realpath(self, path: str) -> str:
        return os.path.realpath(path, strict=True)

    def lstat(self, path: str) -> os.stat_result:
        return os.lstat(path)

    def stat(self, path: str) -> os.stat_result:
        return os.stat(path)

    def read(self, path: str) -> bytes:
        with open(path, "rb") as file:
            return file.read()

    def listdir(self, path: str) -> list[str]:
        return os.listdir(path)


_FILES = _Files()


class _Unusual(Exception):
    """No repository, for no reason a reader is told."""


_T = TypeVar("_T")


def _absent_or(call: Callable[[str], _T], path: str) -> _T | None:
    """``call(path)``; ``None`` where it fails as absent (not found, not a directory);
    :class:`_Unusual` where it fails otherwise (an error)."""
    try:
        return call(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, ValueError) as error:  # ValueError: a NUL byte in the path
        raise _Unusual from error


def _found(call: Callable[[str], _T], path: str) -> _T:
    """``call(path)``; any failure, absent included, is :class:`_Unusual`."""
    found = _absent_or(call, path)
    if found is None:
        raise _Unusual
    return found


def _is_dir(result: os.stat_result | None) -> bool:
    return result is not None and stat.S_ISDIR(result.st_mode)


def _read_file(files: _Files, path: str) -> bytes | None:
    """The bytes of a file the reader reads (``config``, ``config.worktree``,
    ``shallow``, ``packed-refs``, a loose ref): tested by ``stat`` first, links followed,
    it must be a REGULAR file, then read; ``None`` where it is absent. Anything else that
    is there (a FIFO, a device, a socket, a directory) is :class:`_Unusual`, and is
    never opened: a FIFO or a device would block, or never end."""
    found = _absent_or(files.stat, path)
    if found is None:
        return None
    if not stat.S_ISREG(found.st_mode):
        raise _Unusual
    return _absent_or(files.read, path)


def read_work_tree(directory: str | os.PathLike[str]) -> WorkTree | NoWorkTree:
    """The work tree ``directory`` is in, as its files say (rule 15 of
    ``v2a3-draft.md``); :class:`NoWorkTree` for anything unusual. It never raises."""
    return _read_work_tree_where(directory, _FILES)


def _read_work_tree_where(
    directory: str | os.PathLike[str], files: _Files
) -> WorkTree | NoWorkTree:
    """:func:`read_work_tree`, through ``files``."""
    try:
        return _read(os.fspath(directory), files)
    except _Unusual:
        return NoWorkTree()


def _walk(given: str, files: _Files) -> tuple[str, str]:
    """The one walk (rule 15, tests 1, 2 and 7): the resolved start and the work tree's
    ROOT, the first directory from the start up where a ``.git`` is found, whatever that
    ``.git`` then gives; :class:`_Unusual` where the walk finds none."""
    # 1. the start: a non-empty absolute path whose text holds no ".." segment (tested
    # before it is resolved, so that no platform's resolution decides), resolved
    # strictly, a directory
    if not given or not os.path.isabs(given) or _has_parent_segment(given):
        raise _Unusual
    try:
        start = files.realpath(given)
    except (OSError, ValueError) as error:
        raise _Unusual from error
    start_stat = _found(files.stat, start)
    if not stat.S_ISDIR(start_stat.st_mode):
        raise _Unusual

    # 2. the walk, and 7. no git directory on the way
    root = start
    while True:
        if root != start and _found(files.lstat, root).st_dev != start_stat.st_dev:
            raise _Unusual  # a file-system boundary
        if _absent_or(files.lstat, os.path.join(root, ".git")) is not None:
            return start, root
        if _absent_or(files.lstat, os.path.join(root, "HEAD")) is not None:
            objects = _absent_or(files.stat, os.path.join(root, "objects"))
            refs = _absent_or(files.stat, os.path.join(root, "refs"))
            if _is_dir(objects) and _is_dir(refs):
                raise _Unusual  # the start is inside a git directory
        parent = os.path.dirname(root)
        if parent == root:
            raise _Unusual  # the file-system root: no .git anywhere
        root = parent


def _read(given: str, files: _Files) -> WorkTree | NoWorkTree:
    # 1., 2. and 7.
    start, root = _walk(given, files)

    # 2. the .git found, links followed: a directory, or a file "gitdir: <path>"
    dot_git = os.path.join(root, ".git")
    found = _found(files.stat, dot_git)
    if stat.S_ISDIR(found.st_mode):
        git_dir = dot_git
    elif stat.S_ISREG(found.st_mode):
        data = _found(files.read, dot_git)
        if not data.startswith(_GITDIR):
            raise _Unusual  # git: "invalid gitfile format"
        named = _decoded(data[len(_GITDIR) :].rstrip(_LINE_ENDS))
        if not named:
            raise _Unusual  # git: "no path in gitfile"
        # relative to the directory holding .git; joined as written, never normalised
        git_dir = os.path.join(root, named)
        if not _is_dir(_found(files.stat, git_dir)):
            raise _Unusual
    else:
        raise _Unusual

    # 4. commondir: absent, or a regular file naming the common directory
    commondir = os.path.join(git_dir, "commondir")
    found_commondir = _absent_or(files.lstat, commondir)
    linked = found_commondir is not None
    common = git_dir
    if found_commondir is not None:
        if not stat.S_ISREG(found_commondir.st_mode):
            raise _Unusual
        named = _decoded(_found(files.read, commondir).rstrip(_LINE_ENDS))
        if named:
            common = os.path.join(git_dir, named)
            if not _is_dir(_found(files.stat, common)):
                raise _Unusual

    # 4. and 5. HEAD: a regular file naming a commit or a branch
    head_path = os.path.join(git_dir, "HEAD")
    if not stat.S_ISREG(_found(files.lstat, head_path).st_mode):
        raise _Unusual
    head = _text(_found(files.read, head_path))
    ref: str | None = None
    if head.startswith(_REF_PREFIX):
        ref = head[len(_REF_PREFIX) :].lstrip(" \t")
        if not ref.startswith(_BRANCH_PREFIX):
            raise _Unusual  # a ref outside refs/heads/
        if not _is_branch_name(ref[len(_BRANCH_PREFIX) :]):
            raise _Unusual  # no name, or one that could leave the ref directory
    elif not _is_commit(head):
        raise _Unusual

    # 6. the common directory is a repository's
    for name in ("objects", "refs"):
        if not _is_dir(_found(files.stat, os.path.join(common, name))):
            raise _Unusual

    # 8. the work tree is the root; 16. the remote. Imported here, never at the
    # module's import: a released ub-needs-exchange has no _origins
    from ub_needs_exchange import _origins

    configuration = _origins._work_tree_config(
        config := _read_file(files, os.path.join(common, "config")),
        lambda: _read_file(files, os.path.join(git_dir, "config.worktree")),
        linked=linked,
    )
    if configuration.refused:
        raise _Unusual
    if configuration.worktree is not None:
        try:
            named_tree = os.path.join(git_dir, os.fsdecode(configuration.worktree))
        except UnicodeDecodeError as error:  # bytes this platform cannot name
            raise _Unusual from error
        tree = _found(files.stat, named_tree)
        if not stat.S_ISDIR(tree.st_mode) or not os.path.samestat(
            tree, _found(files.stat, root)
        ):
            raise _Unusual

    shallow = _read_file(files, os.path.join(common, "shallow")) is not None
    repo_path = _repo_path(
        root,
        start,
        lambda parent, segment: _spelled_in(parent, segment, files, files.listdir),
    )

    commit = head if ref is None else _resolve_ref(common, ref, files)
    if commit is None:
        if _is_dir(_absent_or(files.stat, os.path.join(common, "reftable"))):
            return NoWorkTree(
                "the repository keeps its refs in the reftable format, which is "
                "not read: no commit, so no repository is written"
            )
        raise _Unusual
    branch = None
    if ref is not None:
        name = ref[len(_BRANCH_PREFIX) :]
        if name != "HEAD" and _is_utf8(name):
            branch = name
    return WorkTree(
        commit=commit,
        branch=branch,
        shallow=shallow,
        repo_path=repo_path if repo_path is None or _is_utf8(repo_path) else None,
        config=config,
        origin_url=None if configuration.dropped else configuration.url,
        origin_dropped=configuration.dropped,
        origin_url_read=configuration.url,
    )


def _has_parent_segment(path: str) -> bool:
    """Whether ``path``'s TEXT, split at the platform's separators (``/``; also ``\\``
    on Windows), has a segment that is exactly ``..``: a test of text, never of the file
    system."""
    if os.sep == "\\":
        path = path.replace("\\", "/")
    return ".." in path.split("/")


#: The bytes a branch name may not hold (rule 15.5): a separator on Windows, a drive
#: or a stream there, and the end of a C string.
_REFUSED_IN_A_NAME = frozenset("\\:\x00")


def _is_branch_name(name: str) -> bool:
    """Whether ``name`` (after ``refs/heads/``) is a branch the reader follows: split at
    ``/``, no segment is empty, ``.`` or ``..``, and it holds no ``\\``, ``:`` or NUL --
    so that the loose ref, joined to the common directory, cannot leave its ``refs``
    directory on any platform. The rest of git's rules for a ref name are not taken."""
    if any(char in _REFUSED_IN_A_NAME for char in name):
        return False
    return all(segment not in ("", ".", "..") for segment in name.split("/"))


def _repo_path(root: str, start: str, spell: Callable[[str, str], str]) -> str:
    """The start (or a file) relative to the root, ``/``-separated, each segment as
    ``spell`` (:func:`_spelled_in`) spells it in its parent."""
    relative = os.path.relpath(start, root)
    if relative == os.curdir:
        return "."
    spelled: list[str] = []
    parent = root
    for segment in relative.split(os.sep):
        segment = spell(parent, segment)
        spelled.append(segment)
        parent = os.path.join(parent, segment)
    return "/".join(spelled)


def _spelled_in(
    parent: str,
    segment: str,
    files: _Files,
    listdir: Callable[[str], list[str] | frozenset[str]],
) -> str:
    """``segment`` spelled as ``parent`` lists it, through ``listdir``: one that is not an
    entry of the listing (on a case-insensitive file system, a spelling of another case)
    is replaced by the entry that is the same file (``lstat``); none, or more than one:
    :class:`_Unusual`."""
    names = _found(listdir, parent)
    if segment in names:
        return segment
    given = _found(files.lstat, os.path.join(parent, segment))
    same = [
        name
        for name in names
        if (entry := _lstat_or_none(files, os.path.join(parent, name))) is not None
        and os.path.samestat(entry, given)
    ]
    if len(same) != 1:
        raise _Unusual
    return same[0]


#: What :meth:`FileTrees.find` gives for a file in the source directory's work tree.
IN_SOURCE_TREE = "source"


@dataclass(frozen=True, slots=True)
class FileTree:
    """The work tree a file is in, where it is not the source directory's."""

    identity: tuple[int, int]
    """Which work tree it is: the device and the file number of its root."""
    tree: WorkTree | None
    """What rule 15 gives with that root as the start; ``None`` for no repository."""
    path: str | None
    """The file below the root, ``/``-separated, each segment spelled as its parent
    directory lists it; ``None`` where it cannot be spelled so, or is not UTF-8."""


class FileTrees:
    """Which work tree each file is in (rule 29 of ``v2a3-draft.md``), for ONE writer:
    what it finds is remembered -- the root found from each directory, the facts of each
    root, the listing of each directory, how each segment is spelled in its parent -- so
    that, however many files are asked for, a work tree is read once and a directory given
    in another case is compared with its parent's entries once; nothing outlives the
    writer.

    :param srcdir: The source directory, as configured.
    """

    def __init__(self, srcdir: str, files: _Files = _FILES) -> None:
        self._files = files
        self._roots: dict[str, tuple[str, tuple[int, int]] | None] = {}
        self._facts: dict[tuple[int, int], WorkTree | None] = {}
        self._listings: dict[str, frozenset[str]] = {}
        self._segments: dict[tuple[str, str], str] = {}
        self._below: dict[str, bool] = {}
        self._found: dict[str, FileTree | str | None] = {}
        self._srcdir = srcdir
        self._source = self._root(srcdir)

    def find(self, path: str) -> FileTree | str | None:
        """Where the file ``path`` (absolute, no ``..`` segment) is: links followed, its
        last segment included, :data:`IN_SOURCE_TREE`, another work tree, or ``None`` for
        none -- a file that does not resolve is in none."""
        if path not in self._found:
            try:
                self._found[path] = self._find(self._files.realpath(path))
            except (OSError, ValueError, _Unusual):
                self._found[path] = None
        return self._found[path]

    def _find(self, file: str) -> FileTree | str | None:
        directory = os.path.dirname(file)
        found = self._root(directory)
        if found is None:
            below = self._source is None and self._is_below_srcdir(directory)
            return IN_SOURCE_TREE if below else None
        root, identity = found
        if self._source is not None and self._source[1] == identity:
            return IN_SOURCE_TREE
        if identity not in self._facts:
            facts = _read_work_tree_where(root, self._files)
            self._facts[identity] = facts if isinstance(facts, WorkTree) else None
        try:
            spelled = _repo_path(root, file, self._spelled)
        except _Unusual:
            spelled = None
        return FileTree(
            identity=identity,
            tree=self._facts[identity],
            path=spelled if spelled is not None and _is_utf8(spelled) else None,
        )

    def _root(self, directory: str) -> tuple[str, tuple[int, int]] | None:
        """The root :func:`_walk` finds from ``directory``, with its identity (never its
        text: one directory can be spelled in two ways); ``None`` where it finds none."""
        if directory not in self._roots:
            try:
                _, root = _walk(directory, self._files)
                self._roots[directory] = (root, self._identity(root))
            except _Unusual:
                self._roots[directory] = None
        return self._roots[directory]

    def _is_below_srcdir(self, directory: str) -> bool:
        """Whether the source directory is ``directory`` or one above it, by identity."""
        if directory not in self._below:
            source = self._identity(self._srcdir)
            above = directory
            while not (below := self._identity(above) == source):
                parent = os.path.dirname(above)
                if parent == above:
                    break  # the file-system root
                above = parent
            self._below[directory] = below
        return self._below[directory]

    def _identity(self, path: str) -> tuple[int, int]:
        """What ``os.path.samestat`` compares of ``path``, links followed."""
        found = _found(self._files.stat, path)
        return (found.st_dev, found.st_ino)

    def _spelled(self, parent: str, segment: str) -> str:
        """:func:`_spelled_in`, remembered."""
        if (parent, segment) not in self._segments:
            self._segments[parent, segment] = _spelled_in(
                parent, segment, self._files, self._listing
            )
        return self._segments[parent, segment]

    def _listing(self, directory: str) -> frozenset[str]:
        if directory not in self._listings:
            self._listings[directory] = frozenset(self._files.listdir(directory))
        return self._listings[directory]


def _lstat_or_none(files: _Files, path: str) -> os.stat_result | None:
    """An entry's ``lstat``, ``None`` where it fails in any way: an entry that cannot
    be examined is not the one sought (the one sought was examined already)."""
    try:
        return files.lstat(path)
    except (OSError, ValueError):
        return None


def _resolve_ref(common_dir: str, ref: str, files: _Files) -> str | None:
    """The sha the branch ``ref`` (``refs/heads/<name>``) names: its loose file in the
    COMMON directory (read by its name as written, through links), then its line in the
    common directory's ``packed-refs``; ``None`` for none. A branch is never read from a
    linked work tree's own git directory, which git never reads one from. A loose ref
    that is there and holds no sha, or a file that fails as an error:
    :class:`_Unusual`.

    ``packed-refs`` is split on LF alone and no CR is dropped, as git reads it (a line
    ending in CR names no ref); a line that names the ref is EXACTLY ``<sha> <ref>``:
    the bytes after its first space are the ref's bytes, nothing more, and the bytes
    before it must be a sha. Two or more lines that name the ref: :class:`_Unusual`
    (git may read either line, or neither where a ``sorted`` header does not match the
    file; which depends on the file's other lines, so a reader that took any one could
    name another commit than git's).

    ``ref``'s name has passed :func:`_is_branch_name`, and the WHOLE ``ref`` is joined
    to the common directory as one string, never segment by segment (on Windows a
    segment such as ``D:x`` would replace the path it is joined to)."""
    data = _read_file(files, os.path.join(common_dir, _ref_file_name(ref)))
    if data is not None:
        sha = _text(data)
        if not _is_commit(sha):
            raise _Unusual  # a symbolic ref, or anything else that is no sha
        return sha
    packed = _read_file(files, os.path.join(common_dir, "packed-refs"))
    if packed is None:
        return None
    wanted = ref.encode("utf-8", "surrogateescape")
    named = []
    for line in packed.split(b"\n"):
        if line.startswith((b"#", b"^")):
            continue  # the header, and a peeled tag's line
        sha, _, name = line.partition(b" ")
        if name == wanted:
            named.append(sha)
    if not named:
        return None
    if len(named) > 1:
        # named twice: which line git reads, if any, depends on the file's other lines
        raise _Unusual
    text = named[0].decode("utf-8", "surrogateescape")
    if not _is_commit(text):
        raise _Unusual
    return text


def _is_commit(sha: str) -> bool:
    return len(sha) in (40, 64) and all(char in _HEX_DIGITS for char in sha)


def _is_utf8(text: str) -> bool:
    """Whether ``text`` was UTF-8 when read: :func:`_decoded` (and the file-system
    encoding, for a path) keeps a byte that is not as a lone surrogate, which no UTF-8
    (and no strict JSON reader) takes."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _text(data: bytes) -> str:
    """The text of a ``HEAD`` or a loose ref: :data:`_TRAILING_BLANKS` dropped at its
    END alone (a blank or a line end at its start is kept, so the text is neither a sha
    nor ``ref:``, as git refuses it)."""
    return _decoded(data.rstrip(_TRAILING_BLANKS))


def _decoded(data: bytes) -> str:
    """``data`` as text, an undecodable byte kept as a surrogate (a ref name or a path
    is the bytes it was written with)."""
    return data.decode("utf-8", "surrogateescape")


def _ref_file_name(ref: str) -> str:
    """The file name of the loose ref ``ref``: its own bytes, through the file-system
    encoding."""
    try:
        return os.fsdecode(ref.encode("utf-8", "surrogateescape"))
    except UnicodeDecodeError:
        return ref
