"""The files-only git reader of the draft needs.json "2a3" (``sphinx_needs._git``).

Rule 15 of ``v2a3-draft.md``, the reader's ONE rule: it does not mirror git's corner
cases; anything unusual gives no repository, the same on every platform and git version,
because a wrong repository is worse than none. Every file-system test is one of three
calls (``lstat``, ``stat``, ``read``); a failure is ABSENT (not found, not a directory) or
an ERROR (anything else: no repository). Its eight tests -- the start, the walk, every
other path, the files that must be files, ``HEAD``, the common directory, no git directory
on the way, the work-tree configuration -- and the remote (rule 16.9) are pinned here, each
construction beside its CONTROL (the nearest ordinary checkout, which keeps its
repository). The ordinary checkouts themselves, made by the machine's ``git``, are
``test_git_checkouts.py``.

Every repository here is a real one, made in ``tmp_path`` by ``git`` (the TEST runs
``git``; the reader never does), then changed by hand where the row needs it. Where a
platform cannot make a construction reliably -- a path that cannot be examined (Windows,
and Linux CI running as root, where modes do not bind), a symbolic link (Windows without
the privilege), a second file system, a case-insensitive directory -- the reader is driven
through :func:`sphinx_needs._git._read_work_tree_where` with a STAND-IN (:class:`StandIn`):
the real calls, except that a named path fails with a given error, ``lstat``\\ s as a link,
or reports another device. Such a row runs through the stand-in on every platform AND as a
real construction where the platform can make one, skipped elsewhere with the reason named.

Where ``git`` itself answers the same question, the reader's answer is held to it only
where every git from 2.41 to 2.56 answers alike: the reader's answer is fixed by the
contract, never by the machine's git, and a git call that fails says which git and why.
"""

from __future__ import annotations

import ast
import contextlib
import errno
import functools
import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from sphinx_needs import _git
from sphinx_needs._git import NoWorkTree, WorkTree, read_work_tree
from ub_needs_exchange import _origins

# No module-wide skip without ``git``: the rows that need no ``git`` binary (the source
# fences, the rows whose fixtures are made by hand) run wherever the module runs; every
# row that makes a repository with ``git`` is skipped through :func:`_git_runner`.

REMOTE = "https://github.com/example-org/example-firmware.git"
REMOTE_REDUCED = {"host": "github.com", "path": "example-org/example-firmware"}


def _env(home: Path) -> dict[str, str]:
    """The environment of every ``git`` call here: no system configuration, a global one
    that does not exist (an empty file to git), ``HOME`` in the test's directory, an
    identity of its own, and no automatic maintenance.

    ``maintenance.auto=false`` stops ``git commit``, ``fetch``, ``merge`` and the like
    from starting ``git maintenance run --auto`` once they are done. That child takes
    ``objects/maintenance.lock`` even when it finds nothing to do, and since git 2.47 it
    detaches (``maintenance.autoDetach``, falling back to ``gc.autoDetach``, both true
    by default), so it can still hold that file, and then remove it, after the command
    returned: a copy of the ``.git`` directory taken then fails on a file that went
    away, and a reader would be reading a repository something else is changing. The
    setting goes in through the environment (``GIT_CONFIG_COUNT``, git 2.31 and later)
    rather than a ``-c`` so that it holds for every ``git`` made with this environment,
    whatever command line it is given, and git passes it on to the ``git`` it starts
    for a submodule or a clone."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        HOME=str(home),
        XDG_CONFIG_HOME=str(home),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=str(home / "no-global-config"),
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0="maintenance.auto",
        GIT_CONFIG_VALUE_0="false",
        GIT_AUTHOR_NAME="probe",
        GIT_AUTHOR_EMAIL="probe@example.org",
        GIT_COMMITTER_NAME="probe",
        GIT_COMMITTER_EMAIL="probe@example.org",
        LC_ALL="C",
    )
    return env


@functools.cache
def _git_version() -> str:
    """What the machine's ``git --version`` prints (the ``git`` on ``PATH``)."""
    completed = subprocess.run(
        ["git", "--version"], capture_output=True, text=True, check=False
    )
    return (completed.stdout or completed.stderr).strip()


def _needs_git(version: tuple[int, int], what: str) -> None:
    """Skip the row where the machine's ``git`` is older than ``version``, which
    ``what`` needs: a git that lacks a command errors, it does not answer."""
    printed = _git_version()
    numbers = printed.removeprefix("git version ").split(".")[:2]
    try:
        found = tuple(int(n) for n in numbers)
    except ValueError:
        return  # a version this cannot read: the row runs, and says which git failed
    if found < version:
        pytest.skip(
            f"needs git {version[0]}.{version[1]} or newer ({what}); found {printed!r}"
        )


@pytest.fixture
def git(tmp_path: Path):
    return _git_runner(tmp_path)


def _git_runner(tmp_path: Path):
    """The ``git`` fixture's function: ``git`` run with :func:`_env`, ``HOME`` in
    ``tmp_path``. Without ``git`` on ``PATH`` the row that asks for it is skipped."""
    if shutil.which("git") is None:
        pytest.skip("needs git: none on PATH")
    home = tmp_path / "home"
    home.mkdir()

    def run(cwd: Path, *args: str, check: bool = True) -> str | None:
        """``git``'s output; with ``check=False``, ``None`` where it exits non-zero.
        With ``check=True`` a non-zero exit fails the test with git's version and its
        ``stderr``: git is a control here, and git's answers change between versions
        (rule 18), so the message must say which git answered and why."""
        completed = subprocess.run(
            [
                "git",
                "-c",
                "init.defaultBranch=main",
                "-c",
                "protocol.file.allow=always",
                *args,
            ],
            cwd=cwd,
            env=_env(home),
            check=False,
            capture_output=True,
            text=True,
            # git's message quotes a path, which may hold a byte that is not UTF-8
            errors="backslashreplace",
        )
        if completed.returncode == 0:
            return completed.stdout.strip()
        if check:
            raise AssertionError(
                f"git {' '.join(args)!r} in {str(cwd)!r} exited "
                f"{completed.returncode} on {_git_version()!r}: "
                f"{completed.stderr.strip()!r}"
            )
        return None

    return run


def _repository(git, root: Path, *, remote: str | None = REMOTE) -> Path:
    """A repository at ``root`` with one commit, a ``docs`` directory and ``remote``."""
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "index.rst").write_text("x\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "one")
    if remote is not None:
        git(root, "remote", "add", "origin", remote)
    return root


def _read(directory: Path | str) -> WorkTree:
    found = read_work_tree(directory)
    assert isinstance(found, WorkTree), found
    return found


def _remote(found: WorkTree) -> dict[str, str] | None:
    """The remote the entry writes: rule 16.9's url, reduced by rule 6."""
    url = found.origin_url
    return None if url is None else _origins.reduce_remote(url)


def _symlink(link: Path, target: Path | str, *, directory: bool = False) -> None:
    """``link`` -> ``target``, or skip: a symbolic link needs a privilege on Windows."""
    try:
        link.symlink_to(target, target_is_directory=directory)
    except (OSError, NotImplementedError):
        pytest.skip("no symbolic links here (Windows without the privilege)")


def _replace_file(path: Path, data: bytes) -> None:
    """``path`` holding exactly ``data``, whether or not it is there and whoever wrote it:
    the file is removed, then made anew. git for Windows marks every ``.git`` it creates
    hidden (``core.hideDotFiles``), and Windows refuses to open an existing hidden file
    with ``CREATE_ALWAYS``, as Python's ``open(path, "w")`` does, so it cannot be written
    over in place; a file made anew carries no such attribute."""
    path.unlink(missing_ok=True)
    path.write_bytes(data)


def _write_packed_refs(root: Path, data: str | bytes, *, append: bool = False) -> None:
    """``root``'s ``.git/packed-refs`` holding exactly ``data`` (a ``str`` as UTF-8),
    or with ``data`` added at its end: in bytes, so the file is the same on every
    platform. Text mode would write each LF as CR LF on Windows, where rule 15.5 (split
    at LF alone, no CR dropped) then finds no line naming the branch, for git and for
    the reader. Every write of the file in this module goes through here, fenced by
    :func:`test_packed_refs_is_written_in_bytes_alone`."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    if append:
        with (root / ".git" / "packed-refs").open("ab") as packed:
            packed.write(raw)
    else:
        (root / ".git" / "packed-refs").write_bytes(raw)


@contextlib.contextmanager
def _unreadable(path: Path, mode: int = 0) -> Iterator[None]:
    """``path`` at ``mode`` (000: nothing in it can be read or searched) for the block,
    its mode restored after (so that ``tmp_path`` can be removed). A mode binds neither
    Windows nor root: skipped there, and the row's stand-in runs instead."""
    if sys.platform == "win32" or os.geteuid() == 0:
        pytest.skip("modes do not bind here (Windows, or running as root)")
    old = stat.S_IMODE(path.stat().st_mode)
    path.chmod(mode)
    try:
        yield
    finally:
        path.chmod(old)


# ------------------------------------------------------------------------------ stand-ins


def _key(path: str | os.PathLike[str]) -> str:
    return os.path.normcase(os.path.normpath(os.fspath(path)))


def _changed(
    result: os.stat_result, *, mode: int | None = None, device: int | None = None
) -> os.stat_result:
    """``result`` with its mode or its device replaced (the ten fields a stat result is
    made of: mode, inode, device, ...)."""
    fields = list(tuple(result)[:10])
    if mode is not None:
        fields[0] = mode
    if device is not None:
        fields[2] = device
    return os.stat_result(fields)


def _error(code: int, path: str | os.PathLike[str]) -> OSError:
    """The ``OSError`` the platform raises for ``code`` (``PermissionError`` for
    ``EACCES``, ``FileNotFoundError`` for ``ENOENT``, ...)."""
    return OSError(code, os.strerror(code), os.fspath(path))


class StandIn(_git._Files):
    """The reader's own calls, except where a test names a path: a call on it fails with
    a given error (:meth:`fail`), its ``lstat`` answers a symbolic link (:meth:`link`;
    ``stat`` still follows the real entry, or fails as the test says), its ``lstat``
    and ``stat`` answer another device (:meth:`device`), or another kind of file -- a
    FIFO, a device, a socket, a directory -- whether or not it is there (:meth:`kind`),
    and its ``read`` FAILS THE TEST (:meth:`forbid`: a reader that opened a FIFO would
    block). Every call is recorded."""

    def __init__(self) -> None:
        self.errors: dict[tuple[str, str], OSError] = {}
        self.links: set[str] = set()
        self.devices: dict[str, int] = {}
        self.kinds: dict[str, int] = {}
        self.forbidden: set[str] = set()
        self.calls: list[tuple[str, str]] = []

    def fail(self, call: str, path: Path | str, code: int) -> StandIn:
        self.errors[call, _key(path)] = _error(code, path)
        return self

    def link(self, path: Path | str) -> StandIn:
        self.links.add(_key(path))
        return self

    def device(self, path: Path | str, device: int) -> StandIn:
        self.devices[_key(path)] = device
        return self

    def kind(self, path: Path | str, kind: int) -> StandIn:
        """``path`` ``stat``\\ s and ``lstat``\\ s as ``kind`` (``stat.S_IFIFO``, ...),
        and its ``read`` fails the test."""
        self.kinds[_key(path)] = kind
        return self.forbid(path)

    def forbid(self, path: Path | str) -> StandIn:
        self.forbidden.add(_key(path))
        return self

    def _call(self, call: str, path: str) -> None:
        self.calls.append((call, path))
        if (error := self.errors.get((call, _key(path)))) is not None:
            raise error

    def realpath(self, path: str) -> str:
        self._call("realpath", path)
        return super().realpath(path)

    def _as_kind(self, path: str) -> os.stat_result | None:
        """``path``'s stand-in kind, as a result made from its own (or, where it is not
        there, its directory's) ``lstat``; ``None`` for a path given no kind."""
        kind = self.kinds.get(_key(path))
        if kind is None:
            return None
        base = path if os.path.lexists(path) else os.path.dirname(path)
        return _changed(super().lstat(base), mode=kind | 0o644)

    def lstat(self, path: str) -> os.stat_result:
        self._call("lstat", path)
        key = _key(path)
        if key in self.links:
            # the entry's own result where it exists, its directory's where it does not
            base = path if os.path.lexists(path) else os.path.dirname(path)
            return _changed(super().lstat(base), mode=stat.S_IFLNK | 0o777)
        if (kind := self._as_kind(path)) is not None:
            return kind
        return _changed(super().lstat(path), device=self.devices.get(key))

    def stat(self, path: str) -> os.stat_result:
        self._call("stat", path)
        if (kind := self._as_kind(path)) is not None:
            return kind
        return _changed(super().stat(path), device=self.devices.get(_key(path)))

    def read(self, path: str) -> bytes:
        self._call("read", path)
        if _key(path) in self.forbidden:
            pytest.fail(f"the reader read {path!r}, which is no regular file")
        return super().read(path)

    def listdir(self, path: str) -> list[str]:
        self._call("listdir", path)
        return super().listdir(path)


def _where(files: _git._Files, directory: Path | str) -> WorkTree | NoWorkTree:
    return _git._read_work_tree_where(directory, files)


def test_the_stand_in_reads_as_the_reader(git, tmp_path: Path):
    """The stand-in changes nothing it is not told to: a repository reads the same
    through it, and every call it saw is one of the reader's five."""
    root = _repository(git, tmp_path / "repo")
    files = StandIn()
    assert _where(files, root / "docs") == read_work_tree(root / "docs")
    assert {call for call, _ in files.calls} == {
        "realpath",
        "lstat",
        "stat",
        "read",
        "listdir",
    }


# ------------------------------------------------------------------- ordinary repositories


def test_a_failing_git_call_says_which_git_and_why(git, tmp_path: Path):
    """The ``git`` fixture's own contract: a call that exits non-zero fails with git's
    version and its ``stderr`` (every git refuses to verify a revision that is not
    there), and with ``check=False`` answers ``None``."""
    root = _repository(git, tmp_path / "repo")
    with pytest.raises(
        AssertionError, match=r"exited 128 on 'git version .*Needed a single revision"
    ):
        git(root, "rev-parse", "--verify", "no-such-revision")
    assert git(root, "rev-parse", "--verify", "no-such-revision", check=False) is None


def test_git_runs_with_no_automatic_maintenance(git, tmp_path: Path):
    """The ``git`` fixture's environment (:func:`_env`) turns ``maintenance.auto`` off,
    for the ``git`` a row runs and for the ``git`` that one starts in a submodule: no
    ``git maintenance run --auto`` is left holding ``objects/maintenance.lock`` while a
    row copies or reads the repository it just committed to."""
    sub = _repository(git, tmp_path / "sub", remote=None)
    assert git(sub, "config", "--get", "maintenance.auto", check=False) == "false"
    top = _repository(git, tmp_path / "top", remote=None)
    git(top, "submodule", "add", "-q", sub.as_uri(), "sub")
    assert (
        git(
            top,
            "submodule",
            "foreach",
            "--quiet",
            "git config --get maintenance.auto",
            check=False,
        )
        == "false"
    )


def test_a_branch(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo")
    found = _read(root / "docs")
    assert found.commit == git(root, "rev-parse", "HEAD")
    assert found.branch == "main" == git(root, "symbolic-ref", "--short", "HEAD")
    assert found.shallow is False
    assert found.repo_path == "docs"
    assert _read(root).repo_path == "."
    assert _remote(found) == REMOTE_REDUCED
    assert found.origin_dropped is None
    assert found.config == (root / ".git" / "config").read_bytes()


def test_a_detached_head_has_no_branch(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo")
    git(root, "checkout", "-q", "--detach")
    found = _read(root / "docs")
    assert found.branch is None
    assert found.commit == git(root, "rev-parse", "HEAD")


def test_a_shallow_clone_and_its_linked_work_tree_say_so(git, tmp_path: Path):
    origin = _repository(git, tmp_path / "origin")
    (origin / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(origin, "add", ".")
    git(origin, "commit", "-q", "-m", "two")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--depth", "1", origin.as_uri(), str(clone))
    assert git(clone, "rev-parse", "--is-shallow-repository") == "true"
    found = _read(clone / "docs")
    assert found.shallow is True
    assert found.commit == git(clone, "rev-parse", "HEAD")
    linked = tmp_path / "linked"
    git(clone, "worktree", "add", "-q", "-b", "side", str(linked))
    found = _read(linked / "docs")
    assert found.shallow is True
    assert found.branch == "side"


def test_a_linked_work_tree_reads_its_own_head_and_the_common_config(
    git, tmp_path: Path
):
    """Rule 15.6's control (against a reader that looked for ``objects/`` in the
    linked work tree's own git directory): a linked work tree's git directory holds no
    ``objects/``; its COMMON directory does, so it is a repository."""
    root = _repository(git, tmp_path / "repo")
    linked = tmp_path / "linked"
    git(root, "worktree", "add", "-q", "-b", "feature", str(linked))
    (linked / "docs" / "new.rst").write_text("z\n", encoding="utf-8")
    git(linked, "add", ".")
    git(linked, "commit", "-q", "-m", "feature")
    git_dir = root / ".git" / "worktrees" / "linked"
    assert git_dir.is_dir() and not (git_dir / "objects").exists()
    found = _read(linked / "docs")
    assert (linked / ".git").is_file()
    assert found.branch == "feature"
    assert found.commit == git(linked, "rev-parse", "HEAD")
    assert found.commit != git(root, "rev-parse", "HEAD")
    assert found.repo_path == "docs"
    assert _remote(found) == REMOTE_REDUCED


def test_a_submodule_is_its_own_work_tree(git, tmp_path: Path):
    """Rule 15.8's control: a submodule's ``config`` sets ``core.worktree`` (relative, to
    the submodule's directory), which is the root the walk found."""
    sub = _repository(
        git, tmp_path / "sub", remote="git@gitlab.example.com:group/sub.git"
    )
    top = _repository(git, tmp_path / "top")
    git(top, "submodule", "add", "-q", sub.as_uri(), "modules/sub")
    inside = top / "modules" / "sub"
    assert (inside / ".git").is_file()
    assert git(inside, "config", "core.worktree") is not None
    found = _read(inside / "docs")
    assert found.commit == git(inside, "rev-parse", "HEAD")
    assert found.repo_path == "docs"
    # a submodule's config names the url it was cloned from: a file URL, no remote
    assert _remote(found) is None


def test_an_absolute_gitdir(git, tmp_path: Path):
    origin = _repository(git, tmp_path / "origin")
    checkout = tmp_path / "checkout"
    git(
        tmp_path,
        "clone",
        "-q",
        "--separate-git-dir",
        str(tmp_path / "elsewhere.git"),
        origin.as_uri(),
        str(checkout),
    )
    text = (checkout / ".git").read_text(encoding="utf-8")
    assert text.startswith("gitdir: /") or text[8:10].endswith(":")
    found = _read(checkout / "docs")
    assert found.commit == git(checkout, "rev-parse", "HEAD")
    assert found.branch == "main"


def test_packed_refs(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo")
    git(root, "pack-refs", "--all")
    assert not (root / ".git" / "refs" / "heads" / "main").exists()
    found = _read(root / "docs")
    assert found.commit == git(root, "rev-parse", "HEAD")
    assert found.branch == "main"


def test_two_remotes_and_credentials(git, tmp_path: Path):
    root = _repository(
        git,
        tmp_path / "repo",
        remote="https://probeuser:S3CRET@github.com:8443/example-org/example-top.git",
    )
    git(root, "remote", "add", "upstream", "https://gitlab.example.com/other/up.git")
    found = _read(root / "docs")
    assert _remote(found) == {"host": "github.com", "path": "example-org/example-top"}


def test_an_unborn_head_and_no_repository(git, tmp_path: Path):
    unborn = tmp_path / "unborn"
    unborn.mkdir()
    git(unborn, "init", "-q")
    assert read_work_tree(unborn) == NoWorkTree()
    plain = tmp_path / "plain" / "docs"
    plain.mkdir(parents=True)
    assert read_work_tree(plain) == NoWorkTree()


def test_a_config_with_an_inline_comment_and_two_urls(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo", remote=None)
    with (root / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write(
            '[remote "origin"]\n'
            f"\turl = {REMOTE} ; the first\n"
            "\turl = https://gitlab.example.com/other/second.git\n"
        )
    found = _read(root / "docs")
    assert found.origin_url == REMOTE
    assert git(root, "remote", "get-url", "origin") == REMOTE


def test_an_empty_url_resets_the_list(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo", remote=None)
    with (root / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write(
            '[remote "origin"]\n'
            "\turl = https://gitlab.example.com/other/second.git\n"
            "\turl =\n"
            f"\turl = {REMOTE}\n"
        )
    found = _read(root / "docs")
    assert found.origin_url == REMOTE


def test_a_head_naming_the_branch_head_has_no_branch(git, tmp_path: Path):
    """Rule 15: ``ref: refs/heads/HEAD`` names a branch whose name is ``HEAD``: its
    commit, and no branch."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    (root / ".git" / "refs" / "heads" / "HEAD").write_text(sha + "\n", encoding="utf-8")
    (root / ".git" / "HEAD").write_text("ref: refs/heads/HEAD\n", encoding="utf-8")
    found = _read(root / "docs")
    assert found.commit == sha
    assert found.branch is None


def _reftable(root: Path) -> Path:
    """A repository on the reftable ref backend, written by hand as git writes one (so
    that no test depends on the machine's git knowing the backend): ``HEAD`` naming
    ``refs/heads/.invalid``, ``refs/heads`` a FILE, ``objects/`` and ``reftable/``."""
    dot_git = root / ".git"
    for name in ("objects", "refs", "reftable"):
        (dot_git / name).mkdir(parents=True)
    (dot_git / "refs" / "heads").write_text(
        "this repository uses the reftable format\n"
    )
    (dot_git / "HEAD").write_text("ref: refs/heads/.invalid\n", encoding="utf-8")
    (root / "docs").mkdir()
    return root / "docs"


def test_a_reftable_repository_says_why_it_has_no_commit(tmp_path: Path):
    """No loose and no packed ref: no commit, and the reason (rule 15)."""
    found = read_work_tree(_reftable(tmp_path / "repo"))
    assert isinstance(found, NoWorkTree)
    assert found.reason is not None and "reftable" in found.reason


def test_a_symlinked_source_directory_is_resolved(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo")
    link = tmp_path / "link"
    _symlink(link, root / "docs", directory=True)
    found = _read(link)
    assert found.repo_path == "docs"
    assert found.commit == git(root, "rev-parse", "HEAD")


def test_the_environment_is_ignored(git, tmp_path: Path, monkeypatch):
    root = _repository(git, tmp_path / "repo")
    other = _repository(git, tmp_path / "other")
    (other / "docs" / "more.rst").write_text("w\n", encoding="utf-8")
    git(other, "add", ".")
    git(other, "commit", "-q", "-m", "more")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(other))
    monkeypatch.setenv("GIT_COMMON_DIR", str(other / ".git"))
    assert _read(root / "docs").commit != _read(other / "docs").commit


# ------------------------------------------------------------------------- the module


#: The modules ``_git.py`` may import, each with the names it may import from them
#: (``None``: only ``import <module>``, unaliased).
ALLOWED_IMPORTS: dict[str, frozenset[str] | None] = {
    "__future__": frozenset({"annotations"}),
    "os": None,
    "stat": None,
    "collections.abc": frozenset({"Callable"}),
    "dataclasses": frozenset({"dataclass"}),
    "typing": frozenset({"TypeVar"}),
    "ub_needs_exchange": frozenset({"_origins"}),
}

#: The ``os`` names ``_git.py`` uses, by attribute (``os.<name>``, ``os.path.<name>``),
#: each a whole attribute chain.
ALLOWED_OS = frozenset(
    {
        "os.PathLike",
        "os.curdir",
        "os.fsdecode",
        "os.fspath",
        "os.listdir",
        "os.lstat",
        "os.path.dirname",
        "os.path.isabs",
        "os.path.join",
        "os.path.realpath",
        "os.path.relpath",
        "os.path.samestat",
        "os.sep",
        "os.stat",
        "os.stat_result",
    }
)


def _dotted(node: ast.expr) -> str | None:
    """``a.b.c`` for an attribute chain rooted at a name, else ``None``."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and (base := _dotted(node.value)) is not None:
        return f"{base}.{node.attr}"
    return None


def _module_tree() -> ast.Module:
    return ast.parse(Path(_git.__file__).read_text(encoding="utf-8"))


def test_the_reader_runs_no_process():
    """By a static allow-list over ``_git.py``'s source: it imports only the modules of
    :data:`ALLOWED_IMPORTS` (``from <module> import`` only the names listed there, no
    alias), and of ``os`` it uses only the names of :data:`ALLOWED_OS`, each as a WHOLE
    attribute chain (``os.path.relpath``; only the longest chain is looked at, so a bare
    ``os.path`` bound to a name is refused) -- ``from os import`` is refused, and so is
    ``os`` used other than as the root of such a chain (``getattr(os, ...)``). Anything
    else is red, whether or not it could start a process; and every name of
    :data:`ALLOWED_OS` is used, so the list is the module's. What it cannot see: a process
    started through a module the allow-list admits, and code built at run time
    (``__import__``, ``eval``), neither of which ``_git.py`` names."""
    tree = _module_tree()
    refused: list[str] = []
    used: set[str] = set()
    os_roots: set[int] = set()
    inner = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_IMPORTS or alias.asname is not None:
                    refused.append(f"import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            names = ALLOWED_IMPORTS.get(node.module or "")
            for alias in node.names:
                if names is None or alias.name not in names or alias.asname:
                    refused.append(f"from {node.module} import {alias.name}")
        elif isinstance(node, ast.Attribute) and id(node) not in inner:
            dotted = _dotted(node)
            if dotted is None or not dotted.startswith("os."):
                continue
            if dotted in ALLOWED_OS:
                used.add(dotted)
            else:
                refused.append(dotted)
            root = node
            while isinstance(root, ast.Attribute):
                root = root.value
            os_roots.add(id(root))
    refused += [
        f"os used as {type(node).__name__}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and node.id == "os" and id(node) not in os_roots
    ]
    assert refused == []
    assert used == ALLOWED_OS


#: The names of the calls that answer a boolean about a path, turning an error into
#: "not there": none of them may appear in ``_git.py``, as an attribute (``os.path.isdir``,
#: ``Path(...).is_dir``) or as a name.
BOOLEAN_CALLS = frozenset(
    {
        "isdir",
        "isfile",
        "exists",
        "lexists",
        "islink",
        "ismount",
        "isjunction",
        "isdevdrive",
        "samefile",
        "is_dir",
        "is_file",
        "is_symlink",
        "is_mount",
        "is_junction",
        "is_fifo",
        "is_socket",
        "is_block_device",
        "is_char_device",
    }
)


def _boolean_calls(tree: ast.Module) -> list[str]:
    return sorted(
        f"{type(node).__name__} {getattr(node, 'attr', getattr(node, 'id', ''))}"
        for node in ast.walk(tree)
        if (isinstance(node, ast.Attribute) and node.attr in BOOLEAN_CALLS)
        or (isinstance(node, ast.Name) and node.id in BOOLEAN_CALLS)
    )


def test_the_reader_makes_no_call_that_answers_a_boolean():
    """Rule 15: every file-system test is ``lstat``, ``stat`` or ``read`` with the
    two failure classes; no call that answers a boolean (``os.path.isdir`` / ``isfile``
    / ``exists`` / ``lexists`` / ``islink``, any ``pathlib.Path.is_*``) is in
    ``_git.py``'s source. The check itself is shown red on one re-introduced call."""
    assert _boolean_calls(_module_tree()) == []
    planted = ast.parse(
        Path(_git.__file__).read_text(encoding="utf-8")
        + "\n\ndef _planted(path):\n    return os.path.isdir(path)\n"
    )
    assert _boolean_calls(planted) == ["Attribute isdir"]


#: The ``str`` / ``bytes`` methods that split or strip at Unicode white space when given
#: no argument (or ``None``): the reader names the bytes it strips or splits at.
WHITE_SPACE_DEFAULTS = frozenset({"strip", "lstrip", "rstrip", "split", "rsplit"})


def _unicode_white_space(tree: ast.Module) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        name = node.func.attr
        default = not node.keywords and (
            not node.args
            or (isinstance(node.args[0], ast.Constant) and node.args[0].value is None)
        )
        if name == "splitlines" or (name in WHITE_SPACE_DEFAULTS and default):
            found.append(f"{name}() at line {node.lineno}")
    return sorted(found)


def test_the_reader_splits_and_strips_at_no_unicode_white_space():
    """Rule 15 (beside the boolean-call fence above): no ``splitlines()`` (it splits at VT, FF, FS,
    GS, RS, U+0085, U+2028 and U+2029 as well as at LF and CR) and no ``strip``,
    ``lstrip``, ``rstrip``, ``split`` or ``rsplit`` with no argument (Unicode white
    space) is in ``_git.py``'s source: the reader strips and splits at the bytes the
    contract names, which a Rust reader can name too (its ``trim()`` and ``lines()``
    differ from Python's). The check itself is shown red on two planted calls."""
    assert _unicode_white_space(_module_tree()) == []
    planted = ast.parse("def _planted(text):\n    return text.strip().splitlines()\n")
    assert _unicode_white_space(planted) == [
        "splitlines() at line 2",
        "strip() at line 2",
    ]


def _source(path: Path) -> str:
    """``path``'s text with every CR LF made LF: under ``* text=auto`` a Windows
    checkout holds every source file, this module too, in CR LF."""
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _names_packed_refs(node: ast.AST, bound: set[str]) -> bool:
    """Whether ``node`` holds the name ``packed-refs`` or a name bound to a path to it."""
    return any(
        (
            isinstance(inner, ast.Constant)
            and isinstance(inner.value, str)
            and inner.value.split("/")[-1] == "packed-refs"
        )
        or (isinstance(inner, ast.Name) and inner.id in bound)
        for inner in ast.walk(node)
    )


def _packed_refs_text_writes(source: str) -> list[str]:
    """Every call in ``source`` that writes a ``packed-refs`` path in text mode:
    ``Path.write_text``, and ``Path.open`` or ``open`` with a mode that writes and
    holds no ``b`` (a mode that is no constant counts as text). A path is one that holds
    the name, or a name a function binds to such a path."""
    found: set[str] = set()
    for function in ast.walk(ast.parse(source)):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        bound = {
            target.id
            for node in ast.walk(function)
            if isinstance(node, ast.Assign)
            and not isinstance(node.value, ast.Call)
            and _names_packed_refs(node.value, set())
            for target in node.targets
            if isinstance(target, ast.Name)
        }
        for node in ast.walk(function):
            if not isinstance(node, ast.Call):
                continue
            func, args = node.func, list(node.args)
            if isinstance(func, ast.Attribute) and func.attr in ("write_text", "open"):
                path, name = func.value, func.attr
            elif isinstance(func, ast.Name) and func.id == "open" and args:
                path, name = args.pop(0), "open"
            else:
                continue
            if not _names_packed_refs(path, bound):
                continue
            if name == "open":
                mode = next((k.value for k in node.keywords if k.arg == "mode"), None)
                if not _writes_text(mode if mode is not None or not args else args[0]):
                    continue
            found.add(f"{name} at line {node.lineno}")
    return sorted(found)


def _writes_text(mode: ast.expr | None) -> bool:
    """Whether an ``open`` mode writes in text mode: no mode reads; a constant writes
    text when it holds ``w``, ``a``, ``x`` or ``+`` and no ``b``; any other expression
    counts as writing text."""
    if mode is None:
        return False
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
        return "b" not in mode.value and bool(set("wax+") & set(mode.value))
    return True


def test_packed_refs_is_written_in_bytes_alone(tmp_path: Path):
    """Every write of a ``packed-refs`` in this module is in bytes, through
    :func:`_write_packed_refs`: by a static fence over the module's own source, no
    ``write_text`` of a ``packed-refs`` path and no ``open`` of one in a text mode that
    writes. Text mode writes each LF as CR LF on Windows, where rule 15.5 then finds no
    line naming the branch (a line ending in CR names no ref, for git and for the
    reader), so a fixture meant to name it names nothing there and the test is red on
    that platform alone. The source is read through :func:`_source`, since a Windows
    checkout holds it in CR LF. The check itself is shown red on three planted writes,
    in LF and in CR LF."""
    assert _packed_refs_text_writes(_source(Path(__file__))) == []
    planted = (
        "def _planted(root, text):\n"
        '    (root / ".git" / "packed-refs").write_text(text, encoding="utf-8")\n'
        '    with open(root / ".git/packed-refs", "w") as file:\n'
        "        file.write(text)\n"
        '    packed = root / ".git" / "packed-refs"\n'
        '    with packed.open("a", encoding="utf-8") as file:\n'
        "        file.write(text)\n"
    )
    expected = ["open at line 3", "open at line 6", "write_text at line 2"]
    assert _packed_refs_text_writes(planted) == expected
    crlf = tmp_path / "planted.py"
    crlf.write_bytes(planted.replace("\n", "\r\n").encode("utf-8"))
    assert "\r" not in _source(crlf)
    assert _packed_refs_text_writes(_source(crlf)) == expected


# ------------------------------------------------------------------- 1. the start


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_start_that_does_not_resolve_strictly_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Rule 15.1: the start ``a/L``, ``L`` a link to ``<b>/locked/sub`` where
    ``b/locked`` cannot be searched, does not resolve strictly: no repository, never
    ``b`` (the unfixed reader's non-strict resolution walked up from ``locked/sub`` to
    ``b``) nor ``a``. Control: the link to ``<b>/open/sub`` gives ``b`` with
    ``repo_path`` ``open/sub``. The stand-in fails the resolution of the start with
    ``EACCES`` and needs no link (so it runs where links need a privilege): its start
    is a directory of ``a``, and its control the same start read without the failure.
    The real construction needs a link and a mode that binds."""
    a = _repository(git, tmp_path / "a")
    if how == "stand-in":
        start = a / "L"
        start.mkdir()
        found = _where(StandIn(), start)
        assert isinstance(found, WorkTree) and found.repo_path == "L", found
        files = StandIn().fail("realpath", start, errno.EACCES)
        assert _where(files, start) == NoWorkTree()
        return
    b = _repository(git, tmp_path / "b", remote="https://github.com/example-org/b.git")
    for name in ("locked", "open"):
        (b / name / "sub").mkdir(parents=True)
    control = a / "C"
    _symlink(control, b / "open" / "sub", directory=True)
    found = _read(control)
    assert found.commit == git(b, "rev-parse", "HEAD")
    assert found.repo_path == "open/sub"
    start = a / "L"
    _symlink(start, b / "locked" / "sub", directory=True)
    with _unreadable(b / "locked"):
        assert read_work_tree(start) == NoWorkTree()


def test_a_start_through_a_link_to_a_missing_directory_gives_no_repository(
    git, tmp_path: Path
):
    """Rule 15.1: ``a/L/missing``, ``L`` a link to ``b/sub``: the start does not
    exist, so it does not resolve: no repository (the unfixed reader gave ``b``, with
    ``repo_path`` ``sub/missing``). Control: ``a/L`` itself gives ``b``."""
    a = _repository(git, tmp_path / "a")
    b = _repository(git, tmp_path / "b")
    (b / "sub").mkdir()
    _symlink(a / "L", b / "sub", directory=True)
    assert _read(a / "L").repo_path == "sub"
    assert read_work_tree(a / "L" / "missing") == NoWorkTree()


@pytest.mark.parametrize("start", ["", "docs", os.path.join(".", "docs")])
def test_an_empty_or_relative_start_gives_no_repository(
    git, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, start: str
):
    """Rule 15.1: the start must be a non-empty ABSOLUTE path; an empty or a relative one
    is no repository, never the working directory's (the unfixed reader read the
    working directory's repository). Control: the same directory, absolute."""
    root = _repository(git, tmp_path / "repo")
    monkeypatch.chdir(root)
    assert _read(root / "docs").repo_path == "docs"
    assert read_work_tree(start) == NoWorkTree()


def test_a_start_that_is_a_file_gives_no_repository(git, tmp_path: Path):
    """Rule 15.1: the resolved start must stat as a DIRECTORY: a regular file inside a
    repository is no repository (the unfixed reader walked to the enclosing one).
    Control: its directory."""
    root = _repository(git, tmp_path / "repo")
    assert _read(root / "docs").repo_path == "docs"
    assert read_work_tree(root / "docs" / "index.rst") == NoWorkTree()


#: Starts whose TEXT has a segment that is exactly ``..`` (``/`` the separator; also
#: ``\\`` on Windows), each relative to the repository's root: a directory then ``..``
#: (which every platform resolves), a regular file then ``..`` (which CPython's strict
#: resolution answers by release and macOS folds), a missing entry then ``..``, and a
#: ``..`` in the middle of a start that names an existing directory.
PARENT_STARTS = {
    "a-directory-then-up": ("docs", "sub", ".."),
    "a-file-then-up": ("docs", "index.rst", ".."),
    "a-missing-entry-then-up": ("docs", "missing", ".."),
    "up-in-the-middle": ("docs", "sub", "..", "sub"),
}


@pytest.mark.parametrize("row", list(PARENT_STARTS))
def test_a_start_holding_a_parent_segment_gives_no_repository(
    git, tmp_path: Path, row: str
):
    """Rule 15.1: a start whose text, split at ``/`` (and at ``\\`` on Windows), has a
    segment that is exactly ``..`` gives no repository, tested BEFORE the start is
    resolved: the stand-in sees no call at all, so no platform's resolution decides
    the answer (the unfixed reader read ``docs`` for a directory then ``..`` on every
    platform, and for a file then ``..`` where the resolution folds it). Controls: the
    same directories with no ``..`` read, and a ``.`` segment changes no answer."""
    root = _repository(git, tmp_path / "repo")
    (root / "docs" / "sub").mkdir()
    assert _read(root / "docs" / "sub").repo_path == "docs/sub"
    assert _read(os.path.join(root, ".", "docs")).repo_path == "docs"
    start = os.path.join(root, *PARENT_STARTS[row])
    files = StandIn()
    assert _where(files, start) == NoWorkTree()
    assert files.calls == []
    assert read_work_tree(start) == NoWorkTree()


@pytest.mark.skipif(
    sys.platform == "win32", reason="on Windows a backslash separates segments"
)
def test_a_backslash_is_no_separator_of_a_start_on_posix(git, tmp_path: Path):
    """Rule 15.1: the start's text is split at ``/`` alone where ``\\`` is no separator,
    so a directory NAMED ``a\\..`` is an ordinary segment: it reads (a reader that split
    at ``\\`` everywhere would refuse it)."""
    root = _repository(git, tmp_path / "repo")
    (root / "docs" / "a\\..").mkdir()
    assert _read(root / "docs" / "a\\..").repo_path == "docs/a\\.."


def test_a_segment_holding_two_dots_is_no_parent_segment(git, tmp_path: Path):
    """Rule 15.1, on every platform: only a segment that is EXACTLY ``..`` is refused,
    so a start through a directory NAMED ``a..b`` reads (a reader that looked for
    ``..`` anywhere in the start's text would refuse it)."""
    root = _repository(git, tmp_path / "repo")
    (root / "docs" / "a..b").mkdir()
    assert _read(root / "docs" / "a..b").repo_path == "docs/a..b"


class _WindowsOs:
    """``os`` as :mod:`sphinx_needs._git` sees it on Windows, for its separator alone:
    every other name is the running platform's, ``altsep`` included. So the rows that
    use it are coupled to the reader reading ``os.sep``, as the reader's ``os`` fence
    (:data:`ALLOWED_OS`) is: a version that read ``os.altsep`` instead is red there, by
    design."""

    sep = "\\"

    def __getattr__(self, name: str) -> object:
        return getattr(os, name)


@pytest.mark.parametrize(
    ("text", "parent"),
    [
        pytest.param("C:/a/../b", True, id="a-slash"),
        pytest.param("C:\\a\\..\\b", True, id="a-backslash"),
        pytest.param("C:/a/..b", False, id="two-dots-starting-a-segment"),
        pytest.param("C:/a/b..", False, id="two-dots-ending-a-segment"),
        pytest.param("\\\\s\\h\\a\\..\\b", True, id="a-unc-start"),
    ],
)
def test_a_windows_start_is_split_at_both_separators(
    monkeypatch: pytest.MonkeyPatch, text: str, parent: bool
):
    """Rule 15.1 on Windows, run on every platform: with ``\\`` the platform's
    separator, the start's text is split at ``/`` AND at ``\\`` (Windows takes both), so
    ``C:/a/../b`` holds a parent segment as ``C:\\a\\..\\b`` and the UNC start
    ``\\\\s\\h\\a\\..\\b`` do; two dots that are not a whole segment are none. A reader
    that split at the platform's separator alone would read ``C:/a/../b`` there."""
    monkeypatch.setattr(_git, "os", _WindowsOs())
    assert _git._has_parent_segment(text) is parent


# ------------------------------------------------------------------------- 2. the walk


@pytest.fixture
def outer(git, tmp_path: Path) -> Path:
    """An OUTER repository, whose remote reduces: a reader that walks past an inner
    ``.git`` would report it."""
    return _repository(
        git, tmp_path / "outer", remote="https://github.com/example-org/OUTER.git"
    )


def _inner(outer: Path, dot_git: str | None) -> Path:
    """``outer/wt/docs``, with ``outer/wt/.git`` a FILE holding ``dot_git``."""
    docs = outer / "wt" / "docs"
    docs.mkdir(parents=True)
    if dot_git is not None:
        _replace_file(outer / "wt" / ".git", dot_git.encode("utf-8"))
    return docs


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_start_whose_git_cannot_be_examined_gives_no_repository(
    git, outer: Path, tmp_path: Path, how: str
):
    """Rule 15.2: a start that holds its own ``.git`` and cannot be
    searched (mode 0600), inside an OUTER repository: ``lstat(<start>/.git)`` fails
    with ``EACCES``, an error, so no repository -- never OUTER (the unfixed reader's
    ``os.path.lexists`` answered "not there" and walked on to it). Control: the same
    start at mode 0755 gives the INNER repository. The stand-in fails that ``lstat``."""
    inner = _repository(
        git, outer / "inner", remote="https://github.com/example-org/INNER.git"
    )
    assert _remote(_read(inner)) == {"host": "github.com", "path": "example-org/INNER"}
    if how == "stand-in":
        files = StandIn().fail("lstat", inner / ".git", errno.EACCES)
        assert _where(files, inner) == NoWorkTree()
    else:
        with _unreadable(inner, 0o600):
            assert read_work_tree(inner) == NoWorkTree()


def _dangling(dot_git: Path) -> None:
    _symlink(dot_git, dot_git.parent / "nothing-here")


def _loop(dot_git: Path) -> None:
    _symlink(dot_git, dot_git.name)


def _fifo(dot_git: Path) -> None:
    if not hasattr(os, "mkfifo"):
        pytest.skip("no FIFOs here (Windows)")
    os.mkfifo(dot_git)


@pytest.mark.parametrize(
    "make", [_dangling, _loop, _fifo], ids=["dangling-link", "link-loop", "fifo"]
)
def test_a_git_that_is_neither_a_directory_nor_a_file_stops_the_walk(outer: Path, make):
    """Rule 15.2: the walk stops at the first directory where ``lstat``
    finds an entry ``.git``; following it (``stat``) must give a directory or a regular
    file, and ANY failure, absent included, is no repository. A dangling link (whose
    ``stat`` fails with ``ENOENT``: a walk that tested ``.git`` with ``stat`` would read
    that as "not there" and name OUTER), a link loop, a FIFO: no repository, never the
    outer one's.

    What git does, observed and never asserted (rule 18): it walks past a dangling link,
    to the outer repository; it walked past a link loop and a FIFO too before 2.54.0
    (measured on 2.41.0 and 2.50.1) and refuses both from 2.54.0."""
    docs = _inner(outer, None)
    make(outer / "wt" / ".git")
    assert read_work_tree(docs) == NoWorkTree()


def test_a_dangling_git_through_the_stand_in_stops_the_walk(outer: Path):
    """Rule 15.2 on every platform: ``.git`` ``lstat``\\ s as a link and its
    ``stat`` fails with ``ENOENT``, as a dangling link's does: no repository, never
    OUTER. Control: without the stand-in's ``.git`` the walk reaches OUTER."""
    docs = _inner(outer, None)
    assert _remote(_read(docs)) == {"host": "github.com", "path": "example-org/OUTER"}
    dot_git = outer / "wt" / ".git"
    files = StandIn().link(dot_git).fail("stat", dot_git, errno.ENOENT)
    assert _where(files, docs) == NoWorkTree()


def _deep(base: Path, length: int) -> str:
    """A chain of directories under ``base`` whose path is ``length`` characters long,
    made through directory descriptors (a path that long cannot be named whole by the
    call that makes its last part on every platform); its path."""
    path = str(base)
    fd = os.open(path, os.O_RDONLY)
    try:
        while len(path) < length:
            name = "d" * min(200, length - len(path) - 1)
            if not name:
                break
            os.mkdir(name, dir_fd=fd)
            nested = os.open(name, os.O_RDONLY, dir_fd=fd)
            os.close(fd)
            fd = nested
            path = os.path.join(path, name)
    finally:
        os.close(fd)
    return path


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_git_whose_path_is_too_long_gives_no_repository(
    git, outer: Path, tmp_path: Path, how: str
):
    """Rule 15.2: a start whose ``<start>/.git`` cannot be ``lstat``\\ ed because the path
    is too long (``ENAMETOOLONG``), inside OUTER, whose own ``.git`` FILE names an
    INNER repository: no repository, never OUTER (the unfixed reader, and git 2.50.1,
    walked on to OUTER). Control: the same ``.git`` file in a short start gives INNER.
    The stand-in fails that ``lstat``; the real construction needs a path limit the
    start can stay under (macOS 1024, Linux 4096 bytes) and ``dir_fd``."""
    inner = _repository(git, tmp_path / "inner")
    dot_git = f"gitdir: {inner / '.git'}\n"
    short = _inner(outer, dot_git).parent
    assert _read(short).commit == git(inner, "rev-parse", "HEAD")
    if how == "stand-in":
        files = StandIn().fail("lstat", short / ".git", errno.ENAMETOOLONG)
        assert _where(files, short) == NoWorkTree()
        return
    if sys.platform == "win32" or not {os.open, os.mkdir} <= os.supports_dir_fd:
        pytest.skip("no path limit a start can stay under here, or no dir_fd")
    limit = os.pathconf(str(outer), "PC_PATH_MAX")
    (outer / "x").mkdir()
    start = _deep(outer / "x", limit - 3)
    os.close(os.open(start, os.O_RDONLY))  # the start itself can still be named
    with open(".git", "w", opener=lambda name, flags: _at(start, name, flags)) as file:
        file.write(dot_git)
    try:
        os.lstat(os.path.join(start, ".git"))
    except OSError as error:
        if error.errno != errno.ENAMETOOLONG:
            pytest.skip(f"the long path fails with {error!r}, not ENAMETOOLONG")
    else:
        pytest.skip("this file system names a path that long")
    assert read_work_tree(start) == NoWorkTree()


def _at(directory: str, name: str, flags: int) -> int:
    """``open`` of ``name`` inside ``directory``, through a descriptor of it."""
    fd = os.open(directory, os.O_RDONLY)
    try:
        return os.open(name, flags, 0o644, dir_fd=fd)
    finally:
        os.close(fd)


@pytest.mark.parametrize(
    "dot_git",
    [
        pytest.param("gitdir: /nonexistent/x/.git\n", id="gitdir-naming-nothing"),
        pytest.param("not a gitdir line\n", id="no-gitdir"),
    ],
)
def test_a_git_file_that_gives_no_git_directory_stops_the_walk(
    git, outer: Path, dot_git: str
):
    """Rule 15.2: a ``.git`` file that names no git directory gives no repository -- never
    the outer repository's. git refuses the directory too."""
    docs = _inner(outer, dot_git)
    assert read_work_tree(docs) == NoWorkTree()
    assert git(docs, "rev-parse", "HEAD", check=False) is None


def test_a_linked_work_tree_whose_main_repository_moved_stops_the_walk(
    git, outer: Path, tmp_path: Path
):
    main = _repository(git, tmp_path / "main")
    wt = outer / "wt"
    git(main, "worktree", "add", "-q", "-b", "side", str(wt))
    assert isinstance(read_work_tree(wt / "docs"), WorkTree)
    main.rename(tmp_path / "moved")
    assert read_work_tree(wt / "docs") == NoWorkTree()
    assert git(wt / "docs", "rev-parse", "HEAD", check=False) is None


#: Why a row that needs a path with a blank at a name's end is skipped on Windows.
NO_BLANK_AT_A_NAME_S_END = (
    "Windows drops a blank at the end of a name, so the path git keeps cannot be made "
    "(or names another file) here; the stand-in row pins the rule everywhere"
)

#: The ``.git`` file's spellings (rule 15.2, as git's ``read_gitfile_gently`` reads one):
#: the bytes, ``{P}`` standing for the git directory, and whether git 2.41.0 and 2.50.1
#: read it (measured on both). It must START with ``gitdir: `` -- one space;
#: every trailing LF and CR is dropped, in any order; every other byte is the path,
#: blanks included, and a byte that is not UTF-8 too (the reader keeps it, never raises).
GIT_FILES = {
    "lf": (b"gitdir: {P}\n", True),
    "crlf": (b"gitdir: {P}\r\n", True),
    "lf-then-cr": (b"gitdir: {P}\n\r", True),
    "no-line-end": (b"gitdir: {P}", True),
    "two-lfs": (b"gitdir: {P}\n\n", True),
    "a-byte-that-is-not-utf8": (b"gitdir: {P}\xff\n", False),
    "no-space": (b"gitdir:{P}\n", False),
    "two-spaces": (b"gitdir:  {P}\n", False),
    "a-tab": (b"gitdir:\t{P}\n", False),
    "a-trailing-blank": (b"gitdir: {P} \n", False),
    "a-leading-blank": (b" gitdir: {P}\n", False),
    "a-blank-line-first": (b"\ngitdir: {P}\n", False),
    "a-byte-order-mark": (b"\xef\xbb\xbfgitdir: {P}\n", False),
    "upper-case": (b"GITDIR: {P}\n", False),
    "no-path": (b"gitdir: \n", False),
}

#: The ``.git`` file rows whose path, as git keeps it, has a blank at a name's end or
#: start (Windows rows skip, :data:`NO_BLANK_AT_A_NAME_S_END`; each has a stand-in twin).
GIT_FILE_BLANKS = ["two-spaces", "a-trailing-blank"]


def _separated(git, tmp_path: Path, where: str) -> tuple[Path, str, str]:
    """A repository whose work tree is ``tmp_path/w`` and whose git directory is
    ``tmp_path/gd``, ``w/.git`` to be written by the row; its commit; and ``gd``'s path as
    the ``.git`` file names it: ``absolute`` (as ``--separate-git-dir`` writes it) or
    ``relative`` (as a submodule's)."""
    w = _repository(git, tmp_path / "w")
    sha = git(w, "rev-parse", "HEAD")
    assert sha is not None
    shutil.move(str(w / ".git"), str(tmp_path / "gd"))
    path = (tmp_path / "gd").as_posix() if where == "absolute" else "../gd"
    return w, sha, path


@pytest.mark.parametrize("where", ["absolute", "relative"])
@pytest.mark.parametrize("spelling", list(GIT_FILES))
def test_a_git_file_is_parsed_as_git_parses_it(
    git, tmp_path: Path, spelling: str, where: str
):
    """Rule 15.2: a ``.git`` file must start with the bytes ``gitdir: ``
    (ONE space); the rest, every trailing LF and CR dropped, is the path, byte for byte
    -- a blank at either end of it is part of it. git reads exactly the spellings
    marked so, and so does the reader; every other gives no repository, as git refuses
    it (the unfixed reader stripped blanks at both ends and after ``gitdir:``, so read
    six of them). A path ending in LF then CR is read (a reader that dropped the LFs,
    then the CRs, kept the LF and gave none); a byte in the path that is not UTF-8
    names no directory here, and the reader gives none WITHOUT RAISING (a reader with a
    strict decode raised out of :func:`read_work_tree`; the byte is file content, so
    the row runs on every file system). The git directory named absolute and relative,
    by hand-made files."""
    if spelling in GIT_FILE_BLANKS and sys.platform == "win32":
        pytest.skip(NO_BLANK_AT_A_NAME_S_END)
    content, reads = GIT_FILES[spelling]
    w, sha, path = _separated(git, tmp_path, where)
    _replace_file(w / ".git", content.replace(b"{P}", os.fsencode(path)))
    if reads:
        assert git(w / "docs", "rev-parse", "HEAD") == sha
        found = _read(w / "docs")
        assert found.commit == sha
        assert found.repo_path == "docs"
    else:
        assert git(w / "docs", "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(w / "docs") == NoWorkTree()


def test_a_git_file_with_no_path_never_reads_the_root_as_the_git_directory(
    git, tmp_path: Path
):
    """Rule 15.2: ``gitdir: `` with nothing after it but a line end
    names no git directory: no repository, as git refuses it ("no path in gitfile") --
    though the work tree's ROOT holds ``HEAD`` (a sha), ``objects/`` and ``refs/``, which
    a reader that joined the empty path to the root read as the git directory. Control:
    ``gitdir: .`` names that root, and git and the reader both read it."""
    w, sha, _ = _separated(git, tmp_path, "relative")
    (w / "HEAD").write_bytes(sha.encode("ascii") + b"\n")
    shutil.copytree(tmp_path / "gd" / "objects", w / "objects")
    shutil.copytree(tmp_path / "gd" / "refs", w / "refs")
    _replace_file(w / ".git", b"gitdir: .\n")
    assert git(w / "docs", "rev-parse", "HEAD") == sha
    assert _read(w / "docs").commit == sha
    _replace_file(w / ".git", GIT_FILES["no-path"][0])
    assert git(w / "docs", "rev-parse", "HEAD", check=False) is None
    assert read_work_tree(w / "docs") == NoWorkTree()


class _Missing(StandIn):
    """A stand-in on which ONE path, compared as written (``normcase`` alone), is not
    there for ``stat``: never through :func:`_key`, whose ``normpath`` folds
    ``<dir>/ ../..`` (a segment `` ..`` then ``..``) back to ``<dir>`` itself."""

    def __init__(self, path: str) -> None:
        super().__init__()
        self.missing = os.path.normcase(path)
        self.asked = False

    def stat(self, path: str) -> os.stat_result:
        if os.path.normcase(path) == self.missing:
            self.asked = True
            raise _error(errno.ENOENT, path)
        return super().stat(path)


@pytest.mark.parametrize("where", ["absolute", "relative"])
@pytest.mark.parametrize("spelling", GIT_FILE_BLANKS)
def test_a_git_file_s_blank_is_part_of_its_path_through_the_stand_in(
    git, tmp_path: Path, spelling: str, where: str
):
    """Rule 15.2, the twin of the blank rows above on every platform: the path as
    git keeps it -- the blank included -- is what the reader ``stat``\\ s; the stand-in
    makes that path absent (on Windows the file system would drop the blank and find
    the git directory), and the reader gives no repository. A reader that stripped the
    blank read the git directory beside it (the unfixed one did)."""
    content, _ = GIT_FILES[spelling]
    w, _, path = _separated(git, tmp_path, where)
    data = content.replace(b"{P}", os.fsencode(path))
    _replace_file(w / ".git", data)
    kept = os.fsdecode(data[len(b"gitdir: ") :].rstrip(b"\r\n"))
    files = _Missing(os.path.join(os.path.realpath(w), kept))
    assert _where(files, w / "docs") == NoWorkTree()
    assert files.asked, "the reader never stat-ed the path as git keeps it"


def _another_git_directory(git, tmp_path: Path, at: Path) -> None:
    """ANOTHER repository's git directory at ``at``: its own commit (another tree, so
    never the same sha as a row's repository made in the same second) and remote."""
    other = _repository(
        git, tmp_path / "other", remote="https://github.com/example-org/OTHER.git"
    )
    (other / "docs" / "other.rst").write_text("other\n", encoding="utf-8")
    git(other, "add", ".")
    git(other, "commit", "-q", "-m", "other")
    shutil.copytree(other / ".git", at)


@pytest.mark.parametrize("stripped", ["another-repository", "nothing"])
def test_a_separate_git_dir_ending_in_a_blank_is_read(
    git, tmp_path: Path, stripped: str
):
    """Rule 15.2, by git commands: ``git init --separate-git-dir
    '<B>/gd '`` writes a ``.git`` file whose path ends in a blank, and git reads THIS
    repository through it. So does the reader -- with ANOTHER repository's git
    directory at ``<B>/gd`` (the unfixed reader stripped the blank and named that
    other repository), and with nothing there (it gave none)."""
    if sys.platform == "win32":
        pytest.skip(NO_BLANK_AT_A_NAME_S_END)
    if stripped == "another-repository":
        _another_git_directory(git, tmp_path, tmp_path / "gd")
    w = tmp_path / "w"
    (w / "docs").mkdir(parents=True)
    (w / "docs" / "index.rst").write_text("x\n", encoding="utf-8")
    git(tmp_path, "init", "-q", "--separate-git-dir", str(tmp_path / "gd "), str(w))
    git(w, "add", ".")
    git(w, "commit", "-q", "-m", "one")
    git(w, "remote", "add", "origin", REMOTE)
    assert (w / ".git").read_bytes().endswith(b"/gd \n")
    sha = git(w, "rev-parse", "HEAD")
    assert _toplevel(git, w / "docs") == w.resolve()
    found = _read(w / "docs")
    assert found.commit == sha
    assert _remote(found) == REMOTE_REDUCED


def test_a_submodule_at_a_path_ending_in_a_blank_is_read(git, tmp_path: Path):
    """Rule 15.2, by git commands: ``git submodule add <up> 'sub '``
    writes ``sub /.git`` = ``gitdir: ../.git/modules/sub `` (relative, the blank kept),
    and git reads the submodule; so does the reader (the unfixed one stripped the blank
    and gave none)."""
    if sys.platform == "win32":
        pytest.skip(NO_BLANK_AT_A_NAME_S_END)
    up = _repository(git, tmp_path / "up", remote=None)
    top = _repository(git, tmp_path / "top")
    git(top, "submodule", "add", "-q", up.as_uri(), "sub ")
    inside = top / "sub "
    assert (inside / ".git").read_bytes() == b"gitdir: ../.git/modules/sub \n"
    sha = git(inside / "docs", "rev-parse", "HEAD")
    assert sha == git(up, "rev-parse", "HEAD")
    found = _read(inside / "docs")
    assert found.commit == sha
    assert found.repo_path == "docs"


@pytest.mark.parametrize(
    "construction",
    ["separate-another-repository", "separate-nothing", "submodule"],
)
def test_a_git_file_path_ending_in_a_blank_through_the_stand_in(
    git, tmp_path: Path, construction: str
):
    """Rule 15.2, the twin of the two tests above on every platform: the git
    directory git made is renamed to a name with no blank, the ``.git`` file names it
    with the blank as git writes it, and the stand-in answers that spelling with the
    renamed directory (:class:`_Aliased`). The reader reads THIS repository -- never
    the other one at the stripped spelling, nor none where nothing is there (the
    unfixed reader's answers)."""
    if construction == "submodule":
        up = _repository(git, tmp_path / "up", remote=None)
        top = _repository(git, tmp_path / "top")
        git(top, "submodule", "add", "-q", up.as_uri(), "sub")
        w = top / "sub"
        modules = top / ".git" / "modules"
        shutil.move(str(modules / "sub"), str(modules / "sub-kept"))
        _replace_file(w / ".git", b"gitdir: ../.git/modules/sub \n")
        alias = os.path.join(os.path.realpath(w), "../.git/modules/sub ")
        real = modules / "sub-kept"
        sha = git(up, "rev-parse", "HEAD")
    else:
        w = _repository(git, tmp_path / "w")
        sha = git(w, "rev-parse", "HEAD")
        real = tmp_path / "gd-kept"
        shutil.move(str(w / ".git"), str(real))
        alias = os.path.join(os.path.realpath(tmp_path), "gd ")
        _replace_file(w / ".git", b"gitdir: " + os.fsencode(alias) + b"\n")
        if construction == "separate-another-repository":
            _another_git_directory(git, tmp_path, tmp_path / "gd")
    found = _where(_Aliased(alias, real), w / "docs")
    assert isinstance(found, WorkTree), found
    assert found.commit == sha
    assert found.repo_path == "docs"
    assert _remote(found) == (None if construction == "submodule" else REMOTE_REDUCED)


def _toplevel(git, directory: Path) -> Path:
    """The work tree git finds for ``directory``, as a resolved path: git prints it with
    ``/`` on every platform, so it is compared as a path, never as text."""
    printed = git(directory, "rev-parse", "--show-toplevel")
    assert printed is not None
    return Path(printed).resolve()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_the_walk_stops_at_a_file_system_boundary(
    git, outer: Path, tmp_path: Path, how: str
):
    """Rule 15.2: an ancestor whose device differs from the resolved
    start's ends the walk with no repository, as git's discovery stops there: a source
    directory on a mounted volume with no ``.git`` of its own, under OUTER, is in no
    repository (the unfixed reader named OUTER). Control: the same directory on OUTER's
    own file system gives OUTER. The stand-in reports another device for the start's
    directories, and is the pin on every platform. The real construction mounts a disk
    image (macOS ``hdiutil``) system-wide, so it runs ONLY when asked for
    (``SPHINX_NEEDS_TEST_MOUNT=1``); every ``hdiutil`` call is time-bound, and a detach
    that fails fails the test."""
    mount = outer / "mnt"
    (mount / "docs").mkdir(parents=True)
    assert _read(mount / "docs").repo_path == "mnt/docs"
    if how == "stand-in":
        device = os.stat(mount).st_dev + 1
        files = StandIn().device(mount, device).device(mount / "docs", device)
        assert _where(files, mount / "docs") == NoWorkTree()
        return
    if os.environ.get(MOUNT_VARIABLE) != "1":
        pytest.skip(
            f"mounts a disk image system-wide: set {MOUNT_VARIABLE}=1 to run it "
            "(the stand-in row pins the rule everywhere)"
        )
    hdiutil = shutil.which("hdiutil")
    if sys.platform != "darwin" or hdiutil is None:
        pytest.skip("no file system can be mounted here without privileges")
    (mount / "docs").rmdir()
    image = tmp_path / "volume.dmg"
    made = _hdiutil(hdiutil, "create", "-quiet", "-size", "2m", "-fs", "HFS+", image)
    if made.returncode != 0:
        pytest.skip(f"hdiutil could not make a disk image: {made.stderr!r}")
    attach = ("attach", "-quiet", "-nobrowse", "-mountpoint", mount, image)
    try:
        # inside the try: an attach that times out or fails may still have mounted
        # the image, and the detach below is attempted whatever happened
        attached = _hdiutil(hdiutil, *attach)
        if attached.returncode != 0:
            pytest.skip(f"hdiutil could not mount the disk image: {attached.stderr!r}")
        (mount / "docs").mkdir()
        assert os.stat(mount).st_dev != os.stat(outer).st_dev
        assert read_work_tree(mount / "docs") == NoWorkTree()
    finally:
        detached = _hdiutil(hdiutil, "detach", "-quiet", "-force", mount)
        # mounted or not is the device, not the detach's exit (which fails where the
        # attach mounted nothing)
        assert os.stat(mount).st_dev == os.stat(outer).st_dev, (
            f"the disk image at {str(mount)!r} is still mounted: hdiutil detach exited "
            f"{detached.returncode}: {detached.stderr!r}; detach it by hand"
        )


#: The variable that asks for the real file-system boundary row, which mounts a disk
#: image system-wide (a killed run would leave it mounted).
MOUNT_VARIABLE = "SPHINX_NEEDS_TEST_MOUNT"


def _hdiutil(hdiutil: str, *args: str | Path) -> subprocess.CompletedProcess[str]:
    """``hdiutil`` with ``args``, failing the test where it does not end in 60 s."""
    try:
        return subprocess.run(
            [hdiutil, *map(str, args)],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired as error:
        pytest.fail(f"hdiutil {args[0]} did not end in 60 s: {error!r}")


# ------------------------------------------------ 3. every other path: an error is no repository


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_an_unreadable_config_gives_no_repository(git, tmp_path: Path, how: str):
    """Rule 15.3: a ``config`` that is there and cannot be read is an error: no
    repository (the unfixed reader gave the repository with no remote). git refuses the
    repository too. Control: readable, the remote is read."""
    root = _repository(git, tmp_path / "repo")
    assert _remote(_read(root / "docs")) == REMOTE_REDUCED
    config = root / ".git" / "config"
    if how == "stand-in":
        files = StandIn().fail("read", config, errno.EACCES)
        assert _where(files, root / "docs") == NoWorkTree()
    else:
        with _unreadable(config):
            assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
            assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("head", ["sha", "ref"])
@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_common_directory_that_cannot_be_searched_gives_no_repository(
    git, tmp_path: Path, head: str, how: str
):
    """Rule 15.3: a git directory apart whose ``commondir`` names a directory
    that is there and cannot itself be searched (mode 0600): its ``objects`` cannot be
    examined, an error, so no repository whatever ``HEAD`` holds (the unfixed reader
    gave a repository with no remote under a sha). git refuses it too. Control: the
    same files at mode 0755 give the commit. The stand-in fails ``stat`` of
    ``<git dir>/../common/objects``, the path as the reader asks for it (``commondir``
    joined to the git directory as written, never normalised), and the row asserts
    that the reader asked for that spelling."""
    main = _repository(git, tmp_path / "main")
    sha = git(main, "rev-parse", "HEAD")
    shutil.copytree(main / ".git", tmp_path / "common")
    git_dir = tmp_path / "gitdir"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text(
        (sha if head == "sha" else "ref: refs/heads/main") + "\n", encoding="utf-8"
    )
    (git_dir / "commondir").write_text("../common\n", encoding="utf-8")
    docs = _inner(tmp_path, f"gitdir: {git_dir}\n")
    assert _read(docs).commit == sha
    if how == "stand-in":
        objects = os.path.join(str(git_dir), "../common", "objects")
        files = StandIn().fail("stat", objects, errno.EACCES)
        assert _where(files, docs) == NoWorkTree()
        assert ("stat", objects) in files.calls, (
            "the reader never stat-ed the path as it joins it"
        )
    else:
        with _unreadable(tmp_path / "common", 0o600):
            assert git(docs, "rev-parse", "HEAD", check=False) is None
            assert read_work_tree(docs) == NoWorkTree()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_an_unsearchable_refs_directory_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Rule 15.3: with ``refs/heads`` unsearchable (mode 0600) and the ref also in
    ``packed-refs``, the loose ref cannot be read, an error: no repository (the unfixed
    reader gave the packed commit). git finds no commit. Control: at mode 0755 the
    packed commit. The stand-in fails the loose ref's ``stat`` (the reader's first call
    on a file it reads) and ``read`` with ``EACCES``, as such a directory does."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    git(root, "pack-refs", "--all")
    assert not (root / ".git" / "refs" / "heads" / "main").exists()
    assert _read(root / "docs").commit == sha
    if how == "stand-in":
        loose = root / ".git" / "refs" / "heads" / "main"
        files = StandIn().fail("stat", loose, errno.EACCES)
        assert _where(files.fail("read", loose, errno.EACCES), root / "docs") == (
            NoWorkTree()
        )
    else:
        with _unreadable(root / ".git" / "refs" / "heads", 0o600):
            assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
            assert read_work_tree(root / "docs") == NoWorkTree()


def test_a_gitdir_under_an_unreadable_directory_gives_no_repository(
    git, outer: Path, tmp_path: Path
):
    """Rule 15.2: a ``.git`` file whose ``gitdir:`` lies under a directory that cannot be
    searched: its ``stat`` fails, no repository, never the outer one's; git refuses
    the directory too."""
    locked = tmp_path / "locked"
    _repository(git, locked / "x")
    docs = _inner(outer, f"gitdir: {locked / 'x' / '.git'}\n")
    with _unreadable(locked):
        assert git(docs, "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(docs) == NoWorkTree()


def test_an_unreadable_refs_directory_gives_no_commit(git, tmp_path: Path):
    """Rule 15.3: with ``refs/heads`` unreadable and the ref not packed, ``HEAD``'s ref
    cannot be read: no repository. git finds the work tree and no commit."""
    root = _repository(git, tmp_path / "repo")
    assert not (root / ".git" / "packed-refs").exists()
    with _unreadable(root / ".git" / "refs" / "heads"):
        assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("head", ["sha", "ref"])
def test_a_common_directory_under_an_unsearchable_one(git, tmp_path: Path, head: str):
    """Rule 15.3: a ``commondir`` naming a directory under one that cannot be searched:
    its ``stat`` fails, no repository, whatever ``HEAD`` holds; git refuses it too."""
    main = _repository(git, tmp_path / "main")
    sha = git(main, "rev-parse", "HEAD")
    shutil.copytree(main / ".git", tmp_path / "locked" / "common")
    git_dir = tmp_path / "gitdir"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text(
        (sha if head == "sha" else "ref: refs/heads/main") + "\n", encoding="utf-8"
    )
    (git_dir / "commondir").write_text("../locked/common\n", encoding="utf-8")
    docs = _inner(tmp_path, f"gitdir: {git_dir}\n")
    assert _read(docs).commit == sha
    with _unreadable(tmp_path / "locked"):
        assert git(docs, "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(docs) == NoWorkTree()


def _gitdir_link_loop(dot_git: Path, other: Path) -> None:
    _symlink(dot_git.parent / "loop", "loop")
    _replace_file(dot_git, b"gitdir: loop\n")


def _gitdir_nul(dot_git: Path, other: Path) -> None:
    _replace_file(dot_git, b"gitdir: x\0y\n")


def _commondir_nul(dot_git: Path, other: Path) -> None:
    shutil.copytree(other / ".git", dot_git)
    (dot_git / "commondir").write_bytes(b"../x\0y\n")


@pytest.mark.parametrize(
    ("make", "git_walks_on"),
    [
        pytest.param(_gitdir_link_loop, False, id="gitdir-link-loop"),
        pytest.param(_gitdir_nul, False, id="gitdir-nul"),
        pytest.param(_commondir_nul, True, id="commondir-nul"),
    ],
)
def test_a_git_path_that_cannot_be_examined_gives_no_repository(
    git, outer: Path, tmp_path: Path, make, git_walks_on: bool
):
    """Rules 15.2 and 15.3: a ``gitdir:`` naming a link to itself (``ELOOP``) or holding a NUL
    byte, or a ``commondir`` holding a NUL byte, cannot be examined: no repository,
    never the outer one's (rule 18: git refuses the first two, and takes the third for
    no git directory and walks on)."""
    other = _repository(git, tmp_path / "other")
    docs = _inner(outer, None)
    make(outer / "wt" / ".git", other)
    if git_walks_on:
        assert _toplevel(git, docs) == outer.resolve()
    else:
        assert git(docs, "rev-parse", "HEAD", check=False) is None
    assert read_work_tree(docs) == NoWorkTree()


def _commondir_link_loop(dot_git: Path, tmp_path: Path) -> None:
    _symlink(dot_git / "cl", "cl")
    (dot_git / "commondir").write_text("cl\n", encoding="utf-8")


def _commondir_absolute_link_loop(dot_git: Path, tmp_path: Path) -> None:
    _symlink(tmp_path / "cl", tmp_path / "cl")
    (dot_git / "commondir").write_text(f"{tmp_path / 'cl'}\n", encoding="utf-8")


def _commondir_absolute_nul(dot_git: Path, tmp_path: Path) -> None:
    (dot_git / "commondir").write_bytes(os.fsencode(tmp_path / "x") + b"\0y\n")


def _commondir_missing(dot_git: Path, tmp_path: Path) -> None:
    (dot_git / "commondir").write_text("../missing\n", encoding="utf-8")


def _commondir_through_a_file(dot_git: Path, tmp_path: Path) -> None:
    (dot_git / "commondir").write_text("HEAD/x\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("make", "git_walks_on"),
    [
        pytest.param(_commondir_link_loop, False, id="commondir-link-loop"),
        pytest.param(
            _commondir_absolute_link_loop, False, id="commondir-absolute-link-loop"
        ),
        pytest.param(_commondir_absolute_nul, True, id="commondir-absolute-nul"),
        pytest.param(_commondir_missing, True, id="commondir-missing"),
        pytest.param(_commondir_through_a_file, False, id="commondir-through-a-file"),
        pytest.param(None, False, id="commondir-file-unreadable"),
    ],
)
def test_a_commondir_naming_no_directory_gives_no_repository(
    git, outer: Path, tmp_path: Path, make, git_walks_on: bool
):
    """Rules 15.3 and 15.4: a ``commondir`` that does not name a directory (it cannot be
    resolved, it is missing, it passes through a file) or that cannot be read gives no
    repository, relative or absolute. Each is a copy of a real repository's git
    directory inside OUTER; rule 18: git refuses the repository or walks on to OUTER."""
    other = _repository(git, tmp_path / "other")
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    shutil.copytree(other / ".git", dot_git)
    assert _read(docs).commit == git(other, "rev-parse", "HEAD")
    if make is None:
        (dot_git / "commondir").write_text(".\n", encoding="utf-8")
        assert _read(docs).commit == git(other, "rev-parse", "HEAD")
        unreadable = _unreadable(dot_git / "commondir")
    else:
        make(dot_git, tmp_path)
        unreadable = contextlib.nullcontext()
    with unreadable:
        if git_walks_on:
            assert _toplevel(git, docs) == outer.resolve()
        else:
            assert git(docs, "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(docs) == NoWorkTree()


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows resolves '..' lexically before the file system, so there a path "
    "through a missing directory or a file followed by '..' names the directory after it",
)
@pytest.mark.parametrize("x", ["missing", "file"])
@pytest.mark.parametrize("kind", ["gitdir", "commondir"])
def test_a_git_path_through_no_directory_then_up_gives_no_repository(
    git, outer: Path, tmp_path: Path, kind: str, x: str
):
    """Rules 15.2 and 15.3: a relative ``gitdir:`` or ``commondir`` is joined as written and
    stat'ed, never normalised: through ``x`` followed by ``..``, with ``x`` missing or a
    regular file, it names nothing (absent, or not a directory): no repository. Each
    starts from a control: with ``x`` a directory, the same text gives OTHER's commit,
    to the reader and to git (which reads a ``commondir`` through a file, rule 18)."""
    other = _repository(git, tmp_path / "other")
    sha = git(other, "rev-parse", "HEAD")
    if kind == "gitdir":
        docs = _inner(outer, "gitdir: ./x/../../../other/.git\n")
        through = outer / "wt" / "x"
    else:
        docs = _inner(outer, None)
        shutil.copytree(other / ".git", outer / "wt" / ".git")
        (outer / "wt" / ".git" / "commondir").write_text("./x/..\n", encoding="utf-8")
        through = outer / "wt" / ".git" / "x"
    through.mkdir()
    assert git(docs, "rev-parse", "HEAD") == sha
    assert _read(docs).commit == sha
    through.rmdir()
    if x == "file":
        through.write_text("", encoding="utf-8")
    if kind == "commondir" and x == "file":
        assert git(docs, "rev-parse", "HEAD") == sha
    else:
        assert git(docs, "rev-parse", "HEAD", check=False) is None
    assert read_work_tree(docs) == NoWorkTree()


@pytest.mark.parametrize(
    "ref",
    [
        pytest.param("refs/heads/main/", id="trailing-slash"),
        pytest.param("refs/heads/main/.", id="trailing-dot"),
    ],
)
def test_a_loose_ref_is_looked_up_by_its_name_as_written(git, tmp_path: Path, ref: str):
    """Rule 15.5: ``ref: <ref>`` is never read through a normalisation that drops a
    trailing ``/`` or ``/.``: the name's empty or ``.`` segment gives no repository
    before any file is looked up, on every platform (Windows, which drops a trailing
    ``.`` segment before the file system sees the path, would otherwise read the loose
    ref ``main``), though ``main`` is loose and packed. git finds no commit either."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    git(root, "pack-refs", "--all")
    (root / ".git" / "refs" / "heads" / "main").write_text(sha + "\n", encoding="utf-8")
    assert _read(root / "docs").commit == sha
    (root / ".git" / "HEAD").write_text(f"ref: {ref}\n", encoding="utf-8")
    assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
    assert read_work_tree(root / "docs") == NoWorkTree()


def test_an_unreadable_loose_ref_gives_no_commit_though_it_is_packed(
    git, tmp_path: Path
):
    """Rule 15.3: a loose ref that is there and cannot be read is an error: no repository,
    never the packed commit; git agrees."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    git(root, "pack-refs", "--all")
    loose = root / ".git" / "refs" / "heads" / "main"
    loose.write_text(sha + "\n", encoding="utf-8")
    assert _read(root / "docs").commit == sha
    with _unreadable(loose):
        assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(root / "docs") == NoWorkTree()


def test_a_ref_name_that_is_not_utf8_gives_no_branch(git, tmp_path: Path):
    """Rule 15: a branch whose name is not UTF-8 is no branch: ``HEAD`` naming
    ``refs/heads/a<FF>b``, packed (a file system may refuse the name as a file), gives
    its commit, as git does, and no branch."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    _write_packed_refs(root, sha.encode("ascii") + b" refs/heads/a\xffb\n", append=True)
    (root / ".git" / "HEAD").write_bytes(b"ref: refs/heads/a\xffb\n")
    assert git(root, "rev-parse", "HEAD") == sha
    found = _read(root / "docs")
    assert found.commit == sha
    assert found.branch is None


def test_a_source_directory_whose_path_is_not_utf8_has_no_repo_path(
    git, tmp_path: Path
):
    """Rule 15: a ``repo_path`` whose bytes are not UTF-8 is not written: a source
    directory ``docs/a<FF>b``, made from bytes, is in the repository, with its commit
    and no ``repo_path``. Only a file system that takes such a name can make it
    (Windows names are UTF-16, APFS refuses it); the reader's code path is pinned
    everywhere by :func:`test_a_repo_path_that_is_not_utf8_is_not_kept`."""
    if sys.platform == "win32":
        pytest.skip("Windows file names are UTF-16: no name that is not UTF-8")
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    raw = os.fsencode(root / "docs") + b"/a\xffb"
    try:
        os.mkdir(raw)
    except OSError:
        pytest.skip("this file system refuses a name that is not UTF-8 (APFS: EILSEQ)")
    directory = Path(os.fsdecode(raw))
    assert git(directory, "rev-parse", "HEAD") == sha
    found = _read(directory)
    assert found.commit == sha
    assert found.branch == "main"
    assert found.repo_path is None


class _Aliased(StandIn):
    """A stand-in on which ``alias`` names the real directory ``real``: every call on
    a path under ``alias`` is made on the same path under ``real``, and the listing of
    ``alias``'s parent shows its name. So a name the platform cannot make reads as if it
    existed."""

    def __init__(self, alias: str, real: Path) -> None:
        super().__init__()
        self.alias, self.real = alias, str(real)

    def _to(self, path: str) -> str:
        if path == self.alias or path.startswith(self.alias + os.sep):
            return self.real + path[len(self.alias) :]
        return path

    def realpath(self, path: str) -> str:
        return path if self._to(path) != path else super().realpath(path)

    def lstat(self, path: str) -> os.stat_result:
        return super().lstat(self._to(path))

    def stat(self, path: str) -> os.stat_result:
        return super().stat(self._to(path))

    def read(self, path: str) -> bytes:
        return super().read(self._to(path))

    def listdir(self, path: str) -> list[str]:
        names = super().listdir(self._to(path))
        if path == os.path.dirname(self.alias):
            names.append(os.path.basename(self.alias))
        return names


def test_a_repo_path_that_is_not_utf8_is_not_kept(git, tmp_path: Path):
    """Rule 15, the code path of the test above on every platform: the stand-in gives
    the source directory ``docs/a\\udcffb`` (the surrogate escape Python holds a byte
    that is not UTF-8 in) as an existing directory: it is in the repository, with its
    commit and no ``repo_path``."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    (root / "docs" / "real").mkdir()
    alias = os.path.join(str(root / "docs"), "a\udcffb")
    found = _where(_Aliased(alias, root / "docs" / "real"), alias)
    assert isinstance(found, WorkTree), found
    assert found.commit == sha
    assert found.repo_path is None
    assert _read(root / "docs").repo_path == "docs"


#: The files the reader reads with no kind test of their own before rule 15.3's
#: (the kind of ``HEAD`` and ``commondir`` is tested by ``lstat``, of a ``.git`` file
#: by ``stat``, already).
FILES_READ = ["config", "config.worktree", "shallow", "packed-refs", "loose-ref"]

#: What else can be at a path: each gives no repository where a file is read.
KINDS = {
    "fifo": stat.S_IFIFO,
    "character-device": stat.S_IFCHR,
    "socket": stat.S_IFSOCK,
    "directory": stat.S_IFDIR,
}


def _consulted(git, tmp_path: Path, name: str) -> tuple[Path, Path]:
    """A repository in which the reader reads the file ``name`` of
    :data:`FILES_READ` -- ``config``; ``config.worktree`` (``extensions.worktreeConfig =
    true``); ``shallow`` (a shallow clone); ``packed-refs`` (the branch packed, no loose
    ref); the loose ref ``refs/heads/main`` -- and that file, which is a regular one.
    The repository reads (each row's control)."""
    if name == "shallow":
        origin = _repository(git, tmp_path / "origin")
        root = tmp_path / "repo"
        git(tmp_path, "clone", "-q", "--depth", "1", origin.as_uri(), str(root))
    else:
        root = _repository(git, tmp_path / "repo")
    if name == "config.worktree":
        _worktree_config(git, root).write_text(
            "[core]\n\tsparseCheckout = true\n", encoding="utf-8"
        )
    elif name == "packed-refs":
        git(root, "pack-refs", "--all")
        assert not (root / ".git" / "refs" / "heads" / "main").exists()
    path = root / ".git" / ("refs/heads/main" if name == "loose-ref" else name)
    assert stat.S_ISREG(path.lstat().st_mode)
    assert isinstance(read_work_tree(root / "docs"), WorkTree)
    return root, path


@pytest.mark.parametrize("kind", list(KINDS))
@pytest.mark.parametrize("name", FILES_READ)
def test_a_file_read_that_is_no_regular_file_gives_no_repository(
    git, tmp_path: Path, name: str, kind: str
):
    """Rule 15.3: every file the reader reads
    is first ``stat``\\ ed, links followed, and must be a REGULAR file; anything else
    that is there -- a FIFO, a character device, a socket, a directory -- gives no
    repository, and is never opened: the stand-in's ``read`` of it FAILS the test, as a
    reader that opened a FIFO would block (the unfixed reader blocked on a FIFO at each
    of the five; at ``shallow``, a reader that tested only that something is there
    read any kind as a shallow clone). Through the stand-in, so it runs on every platform; the control is
    the same file, regular, which reads."""
    root, path = _consulted(git, tmp_path, name)
    files = StandIn().kind(path, KINDS[kind])
    assert _where(files, root / "docs") == NoWorkTree()


#: A child that reads a work tree and prints the answer.
READ_IN_A_CHILD = (
    "import sys\n"
    "from sphinx_needs._git import read_work_tree\n"
    "print(repr(read_work_tree(sys.argv[1])))\n"
)


def _read_in_a_child(directory: Path, seconds: int = 30) -> str:
    """The reader's answer for ``directory``, read in a child process that must end in
    ``seconds``: a reader that blocks fails the test, never hangs the suite."""
    try:
        done = subprocess.run(
            [sys.executable, "-c", READ_IN_A_CHILD, str(directory)],
            capture_output=True,
            text=True,
            timeout=seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"the reader did not end in {seconds} s: it blocked")
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.mark.parametrize("name", FILES_READ)
def test_a_real_fifo_where_a_file_is_read_gives_no_repository(
    git, tmp_path: Path, name: str
):
    """Rule 15.3, for real where the platform has FIFOs: a FIFO in place of the
    file gives no repository AT ONCE. The reader runs in a child with a timeout, so a
    reader that opened the FIFO (and blocked) fails the row in seconds."""
    if not hasattr(os, "mkfifo"):
        pytest.skip("no FIFOs here (Windows)")
    root, path = _consulted(git, tmp_path, name)
    path.unlink()
    os.mkfifo(path)
    assert _read_in_a_child(root / "docs") == repr(NoWorkTree())


@pytest.mark.parametrize("name", FILES_READ)
def test_a_real_directory_where_a_file_is_read_gives_no_repository(
    git, tmp_path: Path, name: str
):
    """Rule 15.3, for real: a directory in place of
    the file gives no repository by the rule, not by the error a read of a directory
    happens to raise (``IsADirectoryError``, ``PermissionError`` on Windows), and never
    a shallow clone for a directory at ``shallow``. git reads
    the repository with a directory at ``shallow``, or at the loose ref of a packed
    branch (rule 18)."""
    root, path = _consulted(git, tmp_path, name)
    path.unlink()
    path.mkdir()
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("name", FILES_READ)
def test_a_file_read_through_a_link_to_a_regular_file_still_reads(
    git, tmp_path: Path, name: str
):
    """Rule 15.3's control (the repo tool's shape): each file a LINK to a regular
    file elsewhere: ``stat`` follows it to a regular file, and the repository reads as
    before (the link is not "anything else")."""
    root, path = _consulted(git, tmp_path, name)
    before = read_work_tree(root / "docs")
    store = tmp_path / "store" / name
    store.parent.mkdir()
    shutil.move(str(path), str(store))
    _symlink(path, store)
    assert read_work_tree(root / "docs") == before


# ------------------------------------------------------- 4. files that must be files


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_commondir_that_is_a_dangling_link_gives_no_repository(
    git, outer: Path, tmp_path: Path, how: str
):
    """Rule 15.4: ``commondir`` is ``lstat``\\ ed; anything but a regular file, a link
    included, gives no repository -- a dangling one too, with ``HEAD`` a sha (the
    unfixed reader took it for absent and the git directory for the common one). git
    refuses it. Control: a blank ``commondir`` names the git directory."""
    other = _repository(git, tmp_path / "other")
    sha = git(other, "rev-parse", "HEAD")
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    shutil.copytree(other / ".git", dot_git)
    (dot_git / "HEAD").write_text(sha + "\n", encoding="utf-8")
    (dot_git / "commondir").write_text("\n", encoding="utf-8")
    assert git(docs, "rev-parse", "HEAD") == sha
    found = _read(docs)
    assert found.commit == sha
    assert _remote(found) == REMOTE_REDUCED
    (dot_git / "commondir").unlink()
    if how == "stand-in":
        files = StandIn().link(dot_git / "commondir")
        assert _where(files, docs) == NoWorkTree()
    else:
        _symlink(dot_git / "commondir", dot_git / "nothing-here")
        assert git(docs, "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(docs) == NoWorkTree()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_commondir_that_is_a_link_to_a_file_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Rule 15.4: a linked work tree's ``commondir`` that is a symbolic link to a regular
    file holding ``../..`` gives no repository. Control: the same bytes as a regular
    ``commondir`` read the linked work tree."""
    main = _repository(git, tmp_path / "main")
    linked = tmp_path / "linked"
    git(main, "worktree", "add", "-q", "-b", "side", str(linked))
    commondir = main / ".git" / "worktrees" / "linked" / "commondir"
    assert _read(linked / "docs").branch == "side"
    if how == "stand-in":
        files = StandIn().link(commondir)
        assert _where(files, linked / "docs") == NoWorkTree()
    else:
        held = tmp_path / "held"
        held.write_bytes(commondir.read_bytes())
        commondir.unlink()
        _symlink(commondir, held)
        assert read_work_tree(linked / "docs") == NoWorkTree()


def test_a_blank_commondir_is_a_linked_work_tree(git, outer: Path, tmp_path: Path):
    """Rules 15.4 and 15.8 (against a reader that took a blank ``commondir`` for the
    MAIN work tree): a ``commondir`` holding a line end alone names the git directory as the
    common one AND makes the work tree a LINKED one, so without
    ``extensions.worktreeConfig`` a common ``core.bare = true`` is not its
    configuration: a repository, as git reads it (git 2.41.0 and 2.50.1: its top, the
    work tree; not bare)."""
    other = _repository(git, tmp_path / "other")
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    shutil.copytree(other / ".git", dot_git)
    (dot_git / "commondir").write_text("\n", encoding="utf-8")
    with (dot_git / "config").open("a", encoding="utf-8") as config:
        config.write("[core]\n\tbare = true\n")
    assert _toplevel(git, docs) == (outer / "wt").resolve()
    found = _read(docs)
    assert found.commit == git(other, "rev-parse", "HEAD")
    assert found.repo_path == "docs"


#: A LINKED work tree's ``commondir`` (git writes ``../..`` and an LF), as git reads
#: it: every trailing LF and CR dropped, in any order, nothing else; the rest the path,
#: byte for byte (``lf-then-cr`` catches a reader that dropped the LFs, then the CRs).
#: Whether git 2.41.0 and 2.50.1 read the work tree (measured on both): a
#: blank at either end is part of the path, and an empty one names the linked git
#: directory itself, which holds no ``objects/`` (15.6).
LINKED_COMMONDIRS = {
    "lf": (b"../..\n", True),
    "crlf": (b"../..\r\n", True),
    "lf-then-cr": (b"../..\n\r", True),
    "no-line-end": (b"../..", True),
    "two-lfs": (b"../..\n\n", True),
    "a-leading-blank": (b" ../..\n", False),
    "a-trailing-blank": (b"../.. \n", False),
    "a-line-end-alone": (b"\n", False),
    "empty": (b"", False),
    "a-blank-and-a-line-end": (b" \n", False),
}

#: The ``commondir`` rows whose path, as git keeps it, has a blank at a name's end or
#: start (Windows rows skip; each has a stand-in twin).
LINKED_COMMONDIR_BLANKS = ["a-leading-blank", "a-trailing-blank"]


def _linked_commondir(git, tmp_path: Path) -> tuple[Path, Path, str]:
    """A linked work tree ``tmp_path/wt`` of ``tmp_path/main`` on branch ``feat``, its
    git directory, and its commit."""
    main = _repository(git, tmp_path / "main")
    wt = tmp_path / "wt"
    git(main, "worktree", "add", "-q", "-b", "feat", str(wt))
    git_dir = main / ".git" / "worktrees" / "wt"
    assert (git_dir / "commondir").read_bytes() == b"../..\n"
    sha = git(wt, "rev-parse", "HEAD")
    assert sha is not None
    return wt, git_dir, sha


@pytest.mark.parametrize("spelling", list(LINKED_COMMONDIRS))
def test_a_commondir_is_parsed_as_git_parses_it(git, tmp_path: Path, spelling: str):
    """Rule 15.4: a ``commondir`` is read with every trailing LF
    and CR dropped and nothing else; the rest, byte for byte, is the path. A linked
    work tree reads exactly where git reads it; a blank at either end of the path
    (git: "Invalid path", "not a git repository"), an empty path or a line end alone
    give no repository, as git refuses them (the unfixed reader stripped the blanks and
    read the two blank rows)."""
    if spelling in LINKED_COMMONDIR_BLANKS and sys.platform == "win32":
        pytest.skip(NO_BLANK_AT_A_NAME_S_END)
    content, reads = LINKED_COMMONDIRS[spelling]
    wt, git_dir, sha = _linked_commondir(git, tmp_path)
    (git_dir / "commondir").write_bytes(content)
    if reads:
        assert git(wt / "docs", "rev-parse", "HEAD") == sha
        found = _read(wt / "docs")
        assert found.commit == sha
        assert found.branch == "feat"
    else:
        assert git(wt / "docs", "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(wt / "docs") == NoWorkTree()


#: A ``commondir`` in a MAIN ``.git`` directory, which holds ``objects/`` and ``refs/``
#: itself: the bytes, whether git 2.41.0 and 2.50.1 read the work tree, and whether
#: the reader does. They differ on one row, a documented gap (rule 18): an EMPTY
#: ``commondir`` names the git directory, as a line end alone does, where git fails to
#: read the file.
MAIN_COMMONDIRS = {
    "a-line-end-alone": (b"\n", True, True),
    "crlf-alone": (b"\r\n", True, True),
    "empty": (b"", False, True),
    "a-blank": (b" ", False, False),
    "a-blank-and-a-line-end": (b" \n", False, False),
    "a-tab-and-a-line-end": (b"\t\n", False, False),
}

#: The rows of :data:`MAIN_COMMONDIRS` whose path is a blank alone (Windows rows skip:
#: there the blank is dropped and the path is the git directory; each has a twin).
MAIN_COMMONDIR_BLANKS = ["a-blank", "a-blank-and-a-line-end", "a-tab-and-a-line-end"]


@pytest.mark.parametrize("spelling", list(MAIN_COMMONDIRS))
def test_a_commondir_in_a_main_git_directory_is_parsed_as_git_parses_it(
    git, tmp_path: Path, spelling: str
):
    """Rule 15.4 (measured in a ``.git`` that is itself a repository's): a
    line end alone (LF or CRLF) names the git directory, which is the common one: a
    repository, as git reads it. A blank or a tab, with or without a line end, is a
    path of its own, which is not there: no repository, as git refuses it (the unfixed
    reader stripped it to nothing and read the repository). An empty file: the reader
    reads the repository where git fails to read the file (rule 18)."""
    if spelling in MAIN_COMMONDIR_BLANKS and sys.platform == "win32":
        pytest.skip(NO_BLANK_AT_A_NAME_S_END)
    content, git_reads, reads = MAIN_COMMONDIRS[spelling]
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    (root / ".git" / "commondir").write_bytes(content)
    told = git(root / "docs", "rev-parse", "HEAD", check=False)
    assert told == (sha if git_reads else None)
    if reads:
        assert _read(root / "docs").commit == sha
    else:
        assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize(
    ("where", "spelling"),
    [
        *(("linked", spelling) for spelling in LINKED_COMMONDIR_BLANKS),
        *(("main", spelling) for spelling in MAIN_COMMONDIR_BLANKS),
    ],
)
def test_a_commondir_s_blank_is_part_of_its_path_through_the_stand_in(
    git, tmp_path: Path, where: str, spelling: str
):
    """Rule 15.4, the twin of the blank rows above on every platform: the path as
    git keeps it -- the blank included -- is what the reader ``stat``\\ s; the stand-in
    makes that path absent (on Windows the file system would drop the blank and find
    the directory without it), and the reader gives no repository. A reader that
    stripped the blank read the repository (the unfixed one did)."""
    if where == "linked":
        wt, git_dir, _ = _linked_commondir(git, tmp_path)
        content = LINKED_COMMONDIRS[spelling][0]
        docs = wt / "docs"
    else:
        root = _repository(git, tmp_path / "repo")
        git_dir = root / ".git"
        content = MAIN_COMMONDIRS[spelling][0]
        docs = root / "docs"
    (git_dir / "commondir").write_bytes(content)
    named = os.fsdecode(content.rstrip(b"\r\n"))
    if where == "linked":
        # the git directory as the reader joins it: the .git file's path, as git wrote it
        written = (wt / ".git").read_bytes()[len(b"gitdir: ") :].rstrip(b"\r\n")
        base = os.fsdecode(written)
    else:
        base = os.path.join(os.path.realpath(root), ".git")
    files = _Missing(os.path.join(base, named))
    assert _where(files, docs) == NoWorkTree()
    assert files.asked, "the reader never stat-ed the path as git keeps it"


def _head_link(how: str, head: Path, files: StandIn) -> None:
    """``head`` a symbolic link to the branch's loose ref: through the stand-in (its
    ``lstat`` answers a link, the bytes stay), or a real link (skipped where none can be
    made)."""
    if how == "stand-in":
        files.link(head)
        return
    sha = head.read_text(encoding="utf-8").strip()
    target = head.parent / "HEAD-target"
    target.write_text(sha + "\n", encoding="utf-8")
    head.unlink()
    _symlink(head, target)


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_head_that_is_a_link_in_the_main_work_tree_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Rule 15.4: ``HEAD`` is ``lstat``\\ ed and must be a regular file: a symbolic link
    gives no repository, whatever it names (git reads the branch it names). Control:
    the regular ``HEAD``."""
    root = _repository(git, tmp_path / "repo")
    assert isinstance(read_work_tree(root / "docs"), WorkTree)
    files = StandIn()
    _head_link(how, root / ".git" / "HEAD", files)
    assert _where(files, root / "docs") == NoWorkTree()


@pytest.fixture
def linked_pair(git, tmp_path: Path) -> tuple[Path, Path]:
    """A main work tree and a linked one (branch ``side``), each with a ``HEAD`` that
    is a sha (so that a link to it can name the same thing)."""
    main = _repository(git, tmp_path / "main")
    linked = tmp_path / "linked"
    git(main, "worktree", "add", "-q", "-b", "side", str(linked))
    return main, linked


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_the_main_head_a_link_leaves_a_linked_work_tree_read(
    git, linked_pair: tuple[Path, Path], how: str
):
    """Rule 15.4, a CONTROL (against a reader that tested the COMMON directory's
    ``HEAD``): the main work tree's ``HEAD`` a link is not the linked work
    tree's ``HEAD``: the linked work tree reads, its branch ``side``."""
    main, linked = linked_pair
    files = StandIn()
    git(main, "checkout", "-q", "--detach")
    _head_link(how, main / ".git" / "HEAD", files)
    found = _where(files, linked / "docs")
    assert isinstance(found, WorkTree), found
    assert found.branch == "side"
    assert found.commit == git(linked, "rev-parse", "HEAD")


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_linked_work_tree_s_own_head_a_link_gives_no_repository(
    git, linked_pair: tuple[Path, Path], how: str
):
    """Rule 15.4 (against a reader that tested the common directory's ``HEAD``, and
    one that tested ``<root>/.git/HEAD``, neither of which this is): the linked
    work tree's OWN ``HEAD`` (in its git directory, under ``.git/worktrees``) a link:
    no repository. Control: it reads with its regular ``HEAD``."""
    main, linked = linked_pair
    assert _read(linked / "docs").branch == "side"
    git(linked, "checkout", "-q", "--detach")
    files = StandIn()
    _head_link(how, main / ".git" / "worktrees" / "linked" / "HEAD", files)
    assert _where(files, linked / "docs") == NoWorkTree()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_head_that_is_a_link_under_a_git_file_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Rule 15.4 (against a reader that tested ``<root>/.git/HEAD``): a work
    tree whose ``.git`` is a FILE naming its git directory elsewhere, whose ``HEAD`` is a
    link: no repository (that reader gave the store's repository). Control: it reads."""
    store = _repository(git, tmp_path / "store")
    git(store, "checkout", "-q", "--detach")
    wt = tmp_path / "wt"
    (wt / "docs").mkdir(parents=True)
    _replace_file(wt / ".git", f"gitdir: {store / '.git'}\n".encode())
    assert _read(wt / "docs").commit == git(store, "rev-parse", "HEAD")
    files = StandIn()
    _head_link(how, store / ".git" / "HEAD", files)
    assert _where(files, wt / "docs") == NoWorkTree()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_head_link_in_a_reftable_repository_gives_no_reason(tmp_path: Path, how: str):
    """Rules 15.4 and 15.10 (against a reader that tested ``HEAD`` after the
    commit/``reftable`` decision): a reftable repository whose ``HEAD`` is a link names
    no ref: no repository, and NO reason (the reason belongs to a repository that passed
    every other test). Control: with a regular ``HEAD``, the reason."""
    docs = _reftable(tmp_path / "repo")
    head = tmp_path / "repo" / ".git" / "HEAD"
    assert read_work_tree(docs).reason is not None
    files = StandIn()
    if how == "stand-in":
        files.link(head)
    else:
        target = head.parent / "HEAD-target"
        target.write_bytes(head.read_bytes())
        head.unlink()
        _symlink(head, target)
    assert _where(files, docs) == NoWorkTree()


@pytest.mark.parametrize(
    "target",
    [
        pytest.param(lambda head: "refs/heads/main", id="relative-with-slashes"),
        pytest.param(
            lambda head: os.path.join("refs", "heads", "main"), id="relative-native"
        ),
        pytest.param(
            lambda head: str(head.parent / "refs" / "heads" / "main"), id="absolute"
        ),
    ],
)
def test_a_head_that_is_a_real_symlink_gives_no_repository(git, tmp_path: Path, target):
    """Rule 15.4: a ``HEAD`` that is a symbolic link to the branch's loose ref gives no
    repository, whichever way the link is spelt -- with ``/`` (which Windows does not
    follow in a link's target: there the link dangles), in the platform's form, or
    absolute. The failure message says what the reader saw."""
    root = _repository(git, tmp_path / "repo")
    head = root / ".git" / "HEAD"
    head.unlink()
    _symlink(head, target(head))
    found = read_work_tree(root / "docs")
    seen = f"HEAD -> {os.readlink(head)!r}; the reader: {found!r}"
    assert found == NoWorkTree(), seen


@pytest.mark.parametrize(
    ("files", "dot_git"),
    [
        pytest.param({}, "dir", id="empty"),
        pytest.param({"config": "[core]\n"}, "dir", id="no-head"),
    ],
)
def test_an_empty_or_invalid_git_directory_stops_the_walk(
    git, outer: Path, files: dict[str, str], dot_git: str
):
    """Rule 15.4: a ``.git`` directory with no ``HEAD`` stops the walk: no repository (git
    walks past it to the outer repository, rule 18)."""
    docs = _inner(outer, None)
    (outer / "wt" / ".git").mkdir()
    for name, text in files.items():
        (outer / "wt" / ".git" / name).write_text(text, encoding="utf-8")
    assert _toplevel(git, docs) == outer.resolve()
    assert read_work_tree(docs) == NoWorkTree()


def _head_a_directory(dot_git: Path) -> None:
    (dot_git / "HEAD").unlink()
    (dot_git / "HEAD").mkdir()


@pytest.mark.parametrize(
    ("make", "locked"),
    [
        pytest.param(_head_a_directory, None, id="head-a-directory"),
        pytest.param(None, "HEAD", id="head-unreadable"),
        pytest.param(None, ".", id="git-directory-unreadable"),
    ],
)
def test_a_git_directory_with_no_usable_head_stops_the_walk(
    git, outer: Path, tmp_path: Path, make, locked: str | None
):
    """Rules 15.3 and 15.4: a ``.git`` directory whose ``HEAD`` is a directory or cannot be
    read (the ``.git`` directory itself unreadable included) gives no repository; git
    walks on, to the outer repository."""
    other = _repository(git, tmp_path / "other")
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    shutil.copytree(other / ".git", dot_git)
    if make is not None:
        make(dot_git)
    with _unreadable(dot_git / locked) if locked else contextlib.nullcontext():
        assert _toplevel(git, docs) == outer.resolve()
        assert read_work_tree(docs) == NoWorkTree()


# ------------------------------------------------------------- 5. HEAD names a branch or a commit


def _tag(git, root: Path) -> str:
    git(root, "tag", "-a", "v1", "-m", "an annotated tag")
    tag = git(root, "rev-parse", "refs/tags/v1")
    assert tag is not None and tag != git(root, "rev-parse", "HEAD")
    return tag


@pytest.mark.parametrize(
    "head",
    [
        pytest.param("ref: refs/tags/v1", id="annotated-tag"),
        pytest.param("ref: refs/remotes/origin/main", id="remote-tracking"),
        pytest.param("ref: refs/heads/", id="no-name"),
        pytest.param("ref: main", id="no-refs-heads"),
        pytest.param("not a head", id="neither"),
        pytest.param("A" * 40, id="uppercase-sha"),
    ],
)
def test_a_head_naming_no_branch_and_no_commit_gives_no_repository(
    git, tmp_path: Path, head: str
):
    """Rule 15.5: ``HEAD``, stripped, must be 40 or 64 lowercase hex digits, or
    ``ref:``, optional spaces and tabs, ``refs/heads/`` and a non-empty name; anything
    else gives no repository -- a ``ref:`` to an annotated tag (the unfixed reader wrote
    the TAG object's id as the commit), to a remote-tracking ref, to ``refs/heads/``
    alone. Every ref the row names exists, loose. Controls: :func:`test_a_branch`,
    :func:`test_a_detached_head_has_no_branch`, and the spellings below."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    _tag(git, root)
    refs = root / ".git" / "refs"
    (refs / "remotes" / "origin").mkdir(parents=True)
    (refs / "remotes" / "origin" / "main").write_text(sha + "\n", encoding="utf-8")
    _write_packed_refs(root, f"{sha} refs/heads/\n", append=True)
    (root / ".git" / "HEAD").write_text(head + "\n", encoding="utf-8")
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize(
    "head",
    [
        pytest.param(b"ref: refs/heads/main\n", id="as-git-writes-it"),
        pytest.param(b"ref:refs/heads/main", id="no-space"),
        pytest.param(b"ref:\t refs/heads/main\r\n", id="tab-and-crlf"),
    ],
)
def test_a_head_naming_a_branch_is_read_however_spaced(
    git, tmp_path: Path, head: bytes
):
    """Rule 15.5: ``ref:`` then optional spaces and tabs; space, tab, CR and
    LF dropped at the file's end. ``ref:refs/heads/main``, which git accepts, names the
    branch too."""
    root = _repository(git, tmp_path / "repo")
    (root / ".git" / "HEAD").write_bytes(head)
    found = _read(root / "docs")
    assert found.branch == "main"
    assert found.commit == git(root, "rev-parse", "refs/heads/main")


#: ``HEAD`` and the loose ref ``refs/heads/main`` (``HEAD`` naming it), as git reads
#: them: ``{sha}`` stands for the commit, ``{SHA}`` for it in upper case. Each row:
#: where, the bytes, whether git 2.41.0 and 2.50.1 give the commit, whether the reader
#: does. Rule 15: only TRAILING space, tab, CR and LF are dropped, and after ``ref:``
#: the spaces and tabs are skipped; a leading blank or line end is kept, so the content
#: is neither a sha nor ``ref:``. The rows where git reads and the reader gives no
#: repository are the documented gaps of rule 18.
HEAD_AND_LOOSE_REF = {
    "HEAD-a-trailing-blank": ("HEAD", b"ref: refs/heads/main \n", True, True),
    "HEAD-a-leading-blank": ("HEAD", b" ref: refs/heads/main\n", False, False),
    "HEAD-two-spaces-after-ref": ("HEAD", b"ref:  refs/heads/main\n", True, True),
    "HEAD-a-tab-after-ref": ("HEAD", b"ref:\trefs/heads/main\n", True, True),
    "HEAD-a-sha-and-a-trailing-blank": ("HEAD", b"{sha} \n", True, True),
    "HEAD-a-sha-and-a-leading-blank": ("HEAD", b" {sha}\n", False, False),
    "HEAD-a-line-end-first": ("HEAD", b"\n{sha}\n", False, False),
    "HEAD-a-sha-a-tab-and-crlf": ("HEAD", b"{sha}\t\r\n", True, True),
    "HEAD-gap-a-line-end-after-ref": ("HEAD", b"ref:\nrefs/heads/main\n", True, False),
    "HEAD-gap-a-cr-after-ref": ("HEAD", b"ref:\rrefs/heads/main\n", True, False),
    "HEAD-gap-a-sha-and-more": ("HEAD", b"{sha} more\n", True, False),
    "HEAD-gap-a-sha-then-a-line": ("HEAD", b"{sha}\nmore\n", True, False),
    "HEAD-gap-upper-case": ("HEAD", b"{SHA}\n", True, False),
    "loose-ref-a-trailing-blank": ("loose-ref", b"{sha} \n", True, True),
    "loose-ref-crlf": ("loose-ref", b"{sha}\r\n", True, True),
    "loose-ref-a-leading-blank": ("loose-ref", b" {sha}\n", False, False),
    "loose-ref-a-line-end-first": ("loose-ref", b"\n{sha}\n", False, False),
    "loose-ref-gap-a-sha-and-more": ("loose-ref", b"{sha} more\n", True, False),
    "loose-ref-gap-a-sha-then-a-line": ("loose-ref", b"{sha}\nmore\n", True, False),
    "loose-ref-gap-upper-case": ("loose-ref", b"{SHA}\n", True, False),
}


@pytest.mark.parametrize("row", list(HEAD_AND_LOOSE_REF))
def test_head_and_a_loose_ref_lose_blanks_at_their_end_only(
    git, tmp_path: Path, row: str
):
    """Rule 15.5: a ``HEAD`` or a loose ref with a LEADING blank or line
    end is neither a sha nor ``ref:``: no repository, as git refuses it (the unfixed
    reader stripped both ends and read it). Trailing blanks and the blanks after
    ``ref:`` are dropped, as git drops them. Every row holds git's answer beside the
    reader's; the ``gap`` rows are where git reads and the reader, by its narrower
    grammar, gives no repository (rule 18) -- never another commit."""
    where, content, git_reads, reads = HEAD_AND_LOOSE_REF[row]
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    assert sha is not None
    data = content.replace(b"{sha}", sha.encode("ascii"))
    data = data.replace(b"{SHA}", sha.upper().encode("ascii"))
    name = "HEAD" if where == "HEAD" else "refs/heads/main"
    (root / ".git" / name).write_bytes(data)
    told = git(root / "docs", "rev-parse", "HEAD", check=False)
    assert told == (sha if git_reads else None)
    if reads:
        assert _read(root / "docs").commit == sha
    else:
        assert read_work_tree(root / "docs") == NoWorkTree()


def test_a_symref_chain_under_refs_heads_gives_no_repository(git, tmp_path: Path):
    """Rule 15.5: ``HEAD`` -> ``refs/heads/a`` -> ``ref: refs/heads/main``: git follows the
    chain; this reader reads one ref, which holds no sha: no repository."""
    root = _repository(git, tmp_path / "repo")
    (root / ".git" / "refs" / "heads" / "a").write_text(
        "ref: refs/heads/main\n", encoding="utf-8"
    )
    (root / ".git" / "HEAD").write_text("ref: refs/heads/a\n", encoding="utf-8")
    assert git(root, "rev-parse", "HEAD") is not None
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("common", ["loose", "packed"])
def test_a_branch_is_read_from_the_common_directory_only(
    git, tmp_path: Path, common: str
):
    """Rule 15.5: a branch is read from the COMMON
    directory, then from its ``packed-refs``; never from a linked work tree's own git
    directory, where git never reads one. Another commit's sha planted at
    ``<main>/.git/worktrees/wt/refs/heads/feat``: the commit is the common ``feat``
    (the unfixed reader gave the planted one), as git gives it -- with the common
    branch loose, and packed."""
    main = _repository(git, tmp_path / "main")
    wt = tmp_path / "wt"
    git(main, "worktree", "add", "-q", "-b", "feat", str(wt))
    feat = git(wt, "rev-parse", "HEAD")
    (main / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(main, "add", ".")
    git(main, "commit", "-q", "-m", "two")
    other = git(main, "rev-parse", "HEAD")
    assert other != feat
    if common == "packed":
        git(main, "pack-refs", "--all")
        assert not (main / ".git" / "refs" / "heads" / "feat").exists()
    planted = main / ".git" / "worktrees" / "wt" / "refs" / "heads" / "feat"
    planted.parent.mkdir(parents=True, exist_ok=True)
    planted.write_text(other + "\n", encoding="utf-8")
    assert git(wt, "rev-parse", "HEAD") == feat
    found = _read(wt / "docs")
    assert found.commit == feat
    assert found.branch == "feat"


@pytest.mark.parametrize("state", ["packed-only", "detached"])
def test_a_linked_work_tree_reads_its_commit_however_its_branch_is_kept(
    git, tmp_path: Path, state: str
):
    """Rule 15.5's controls: a linked work tree whose branch is only in the
    common ``packed-refs``, and one whose ``HEAD`` is detached (a sha in its own git
    directory), read their commit."""
    main = _repository(git, tmp_path / "main")
    wt = tmp_path / "wt"
    git(main, "worktree", "add", "-q", "-b", "feat", str(wt))
    if state == "packed-only":
        git(main, "pack-refs", "--all")
        assert not (main / ".git" / "refs" / "heads" / "feat").exists()
    else:
        git(wt, "checkout", "-q", "--detach")
    found = _read(wt / "docs")
    assert found.commit == git(wt, "rev-parse", "HEAD")
    assert found.branch == (None if state == "detached" else "feat")


def test_packed_refs_name_a_branch_by_its_whole_name(git, tmp_path: Path):
    """Rule 15.5 (against a reader that matched a line by the ref's last segment):
    ``refs/heads/feature/main`` and ``refs/heads/main``, both packed (git
    sorts ``feature/main`` first) and at different commits: the branch ``main`` is
    ``main``'s commit, never ``feature/main``'s."""
    root = _repository(git, tmp_path / "repo")
    first = git(root, "rev-parse", "HEAD")
    git(root, "branch", "feature/main")
    (root / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "two")
    main = git(root, "rev-parse", "HEAD")
    assert main != first
    git(root, "pack-refs", "--all")
    packed = (root / ".git" / "packed-refs").read_text(encoding="utf-8")
    assert packed.index(" refs/heads/feature/main\n") < packed.index(
        " refs/heads/main\n"
    )
    found = _read(root / "docs")
    assert found.commit == main
    assert found.branch == "main"


#: The header line ``git pack-refs`` writes.
PACKED_HEADER = "# pack-refs with: peeled fully-peeled sorted \n"


@pytest.mark.parametrize(
    ("packed", "reads"),
    [
        pytest.param(
            PACKED_HEADER + "{sha} refs/heads/main\n", True, id="as-git-writes-it"
        ),
        pytest.param(
            PACKED_HEADER.replace("\n", "\r\n") + "{sha} refs/heads/main\r\n",
            False,
            id="crlf",
        ),
        pytest.param("{sha} refs/heads/main\r\n", False, id="crlf-without-the-header"),
        pytest.param(
            PACKED_HEADER + "{other} refs/heads/x\r{sha} refs/heads/main\n",
            False,
            id="a-lone-cr-between-two-lines",
        ),
        pytest.param(
            PACKED_HEADER + "{other} refs/heads/other\x0c{sha} refs/heads/main\n",
            False,
            id="a-form-feed-between-two-lines",
        ),
        pytest.param(
            PACKED_HEADER + "{sha} refs/heads/main \n", False, id="a-trailing-blank"
        ),
        pytest.param(
            PACKED_HEADER + "{sha}  refs/heads/main\n", False, id="two-spaces"
        ),
        pytest.param(
            PACKED_HEADER + " {sha} refs/heads/main\n", False, id="a-leading-blank"
        ),
        pytest.param(
            PACKED_HEADER + "{nosha} refs/heads/main\n",
            False,
            id="a-first-field-that-is-no-sha",
        ),
    ],
)
def test_a_packed_refs_line_is_exactly_a_sha_a_space_and_the_ref(
    git, tmp_path: Path, packed: str, reads: bool
):
    """Rule 15.5: ``packed-refs`` is split at LF alone and NO CR is
    dropped, and the line that names the ref is EXACTLY ``<sha>``, one space, the ref:
    nothing before, nothing after. So a line ending in CR does not name the ref: a CRLF
    ``packed-refs``, with or without its header, gives no commit, as git (2.41.0 and
    2.50.1) finds none (a reader that dropped one CR read it). A lone CR or a
    form feed between two lines (ONE line here; a reader that split it as Python's
    ``splitlines`` does saw two, and read the second), a trailing or a leading blank,
    two spaces: no line names the ref, so no commit and no repository. A line that
    names the ref and whose first field is no sha (forty ``g``): no repository, never
    that field as the commit. git finds no commit in any of them. Control: as git
    writes it."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    (root / ".git" / "refs" / "heads" / "main").unlink()
    _write_packed_refs(root, packed.format(sha=sha, other="1" * 40, nosha="g" * 40))
    found = read_work_tree(root / "docs")
    if reads:
        assert isinstance(found, WorkTree), found
        assert found.commit == sha
    else:
        assert found == NoWorkTree()
        assert git(root / "docs", "rev-parse", "HEAD", check=False) is None


@pytest.mark.parametrize("second", ["another-commit", "the-same-commit"])
@pytest.mark.parametrize("header", [True, False], ids=["sorted-header", "no-header"])
def test_packed_refs_naming_the_branch_twice_give_no_repository(
    git, tmp_path: Path, header: bool, second: str
):
    """Rule 15.5: ``packed-refs`` with two lines that name the branch gives no
    repository, whatever the two shas, with git's ``sorted`` header or without it. git
    writes no such file, but keeps one (``git pack-refs`` rewrites both lines). On this
    two-line file git reads the last line, where the unfixed reader took the first;
    which line git reads, if any, depends on the file's other lines, so a hand-made or
    merged file could otherwise name another commit than git's. Controls: one line reads, and
    the lookup is reached only where there is no loose ref (the loose ref beside the
    same two lines reads). Lines apart:
    :func:`test_packed_refs_naming_the_branch_on_lines_apart_give_no_repository`."""
    root = _repository(git, tmp_path / "repo")
    first = git(root, "rev-parse", "HEAD")
    (root / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "two")
    last = git(root, "rev-parse", "HEAD") if second == "another-commit" else first
    lines = f"{first} refs/heads/main\n{last} refs/heads/main\n"
    packed = (PACKED_HEADER if header else "") + lines
    _write_packed_refs(root, packed)
    assert _read(root / "docs").commit == git(root, "rev-parse", "refs/heads/main")
    loose = root / ".git" / "refs" / "heads" / "main"
    loose.unlink()
    assert git(root / "docs", "rev-parse", "HEAD") == last
    assert read_work_tree(root / "docs") == NoWorkTree()
    _write_packed_refs(
        root, (PACKED_HEADER if header else "") + f"{first} refs/heads/main\n"
    )
    assert _read(root / "docs").commit == first


@pytest.mark.parametrize("header", [True, False], ids=["sorted-header", "no-header"])
def test_packed_refs_naming_the_branch_on_lines_apart_give_no_repository(
    git, tmp_path: Path, header: bool
):
    """Rule 15.5: two lines that name the branch give no repository wherever they sit,
    another line between them too, with git's ``sorted`` header or without it (a reader
    that looked for a second line only next to the first, or that trusted the header
    and stopped at the first line sorting after the branch, would read the first line).

    On this very file git (2.41.0 and 2.50.1) gives the FIRST line's commit under the
    ``sorted`` header and the last line's without the header: which line git reads, if
    any, depends on the file's other lines, so no reader can follow it.
    Control: one line naming the branch, beside the other line, reads."""
    root = _repository(git, tmp_path / "repo")
    first = git(root, "rev-parse", "HEAD")
    (root / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "two")
    last = git(root, "rev-parse", "HEAD")
    assert last != first
    head = PACKED_HEADER if header else ""
    (root / ".git" / "refs" / "heads" / "main").unlink()
    _write_packed_refs(
        root,
        head
        + f"{first} refs/heads/main\n"
        + f"{first} refs/heads/other\n"
        + f"{last} refs/heads/main\n",
    )
    # git: `first` under the header, `last` without it (measured, see above)
    assert read_work_tree(root / "docs") == NoWorkTree()
    _write_packed_refs(
        root, head + f"{first} refs/heads/main\n{first} refs/heads/other\n"
    )
    assert _read(root / "docs").commit == first


@pytest.mark.parametrize(
    "other",
    [
        pytest.param("refs/heads/x/refs/heads/main", id="a-branch-ending-in-the-ref"),
        pytest.param("refs/heads/x refs/heads/main", id="a-name-holding-a-space"),
    ],
)
def test_a_packed_line_names_only_the_ref_that_is_its_whole_name(
    git, tmp_path: Path, other: str
):
    """Rule 15.5: a line NAMES the branch only when its bytes after its first space are
    exactly the ref's, so a line whose name merely holds or ends in
    ``refs/heads/main`` -- the branch ``x/refs/heads/main``, or a name holding a space --
    is no second line naming ``main``: beside the one line ``<sha> refs/heads/main``,
    that line's commit is read, which git reads too (2.41.0 and 2.50.1, both lines). A
    reader that counted the lines that CONTAIN the ref, or that END in it, would give
    no repository."""
    root = _repository(git, tmp_path / "repo")
    first = git(root, "rev-parse", "HEAD")
    (root / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "two")
    main = git(root, "rev-parse", "HEAD")
    (root / ".git" / "refs" / "heads" / "main").unlink()
    _write_packed_refs(root, f"{first} {other}\n{main} refs/heads/main\n")
    found = _read(root / "docs")
    assert found.commit == main
    assert found.branch == "main"
    if "/x/" in other:
        assert git(root / "docs", "rev-parse", "HEAD") == main


def test_a_line_naming_the_branch_with_no_sha_still_counts(git, tmp_path: Path):
    """Rule 15.5: every line that names the branch counts, whatever its sha: with no
    header, ``not-a-sha refs/heads/main`` then ``<sha> refs/heads/main`` are two lines
    naming ``main``, so no repository (a reader that counted only the lines whose sha is
    valid would read the second). On this file git (2.41.0 and 2.50.1) finds no commit
    either."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    (root / ".git" / "refs" / "heads" / "main").unlink()
    _write_packed_refs(root, f"not-a-sha refs/heads/main\n{sha} refs/heads/main\n")
    assert read_work_tree(root / "docs") == NoWorkTree()
    _write_packed_refs(root, f"{sha} refs/heads/main\n")
    assert _read(root / "docs").commit == sha


def test_a_line_naming_the_branch_in_another_case_is_another_ref(git, tmp_path: Path):
    """Rule 15.5: a line names the branch only by the ref's exact bytes, never folded
    to one case: under the ``sorted`` header, ``<first> refs/heads/Main`` beside
    ``<second> refs/heads/main`` is one line naming ``main``, and ``<second>`` is read
    (a reader that counted a name equal to the ref ignoring case would give no
    repository). git (2.41.0 and 2.50.1) reads ``<second>`` too."""
    root = _repository(git, tmp_path / "repo")
    first = git(root, "rev-parse", "HEAD")
    (root / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "two")
    second = git(root, "rev-parse", "HEAD")
    (root / ".git" / "refs" / "heads" / "main").unlink()
    _write_packed_refs(
        root, PACKED_HEADER + f"{first} refs/heads/Main\n{second} refs/heads/main\n"
    )
    found = _read(root / "docs")
    assert found.commit == second
    assert found.branch == "main"


#: Branch names after ``refs/heads/`` in ``HEAD``: the loose ref files each row plants
#: (holding a second commit's sha), whether the reader reads that commit, and whether
#: git's ``check-ref-format`` accepts the name (``None``: a name no argument can carry).
#: Rule 15.5 refuses a name with an empty, ``.`` or ``..`` segment, or holding ``\\``,
#: ``:`` or NUL; the rows git refuses and the reader reads (``.x``, ``a.lock``,
#: ``a..b``) are the documented gap of rule 18: names that cannot leave the directory.
BRANCH_NAMES = {
    "plain": ("main", ("main",), True, True),
    "nested": (
        "dependabot/npm_and_yarn/lodash-4.17.21",
        ("dependabot/npm_and_yarn/lodash-4.17.21",),
        True,
        True,
    ),
    "an-at": ("@", ("@",), True, True),
    "a-segment-ending-in-a-dot": ("a./b", ("a./b",), True, True),
    "an-empty-segment": ("a//b", ("a/b",), False, False),
    "a-dot-segment-first": ("./a", ("a",), False, False),
    "a-dot-segment-last": ("a/.", ("a/x",), False, False),
    "a-parent-segment": ("a/..", ("a/x",), False, False),
    "only-a-parent": ("..", (), False, False),
    "a-trailing-slash": ("a/", ("a/x",), False, False),
    "a-backslash": ("a\\b", ("a\\b",), False, False),
    "a-colon": ("a:b", ("a:b",), False, False),
    "a-drive": ("D:x", ("D:x",), False, False),
    "a-nul": ("a\x00b", ("a",), False, None),
    "gap-a-leading-dot": (".x", (".x",), True, False),
    "gap-a-lock-suffix": ("a.lock", ("a.lock",), True, False),
    "gap-two-dots": ("a..b", ("a..b",), True, False),
}


def _plant(heads: Path, name: str, sha: str) -> None:
    """A loose ref file at ``heads``/``name`` holding ``sha``, where the platform can
    make one (Windows cannot name a file with ``\\`` and makes ``a:b`` a stream): the
    row's answer is the reader's whether or not the file is there."""
    path = os.path.join(heads, name)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write(sha + "\n")
    except OSError:
        pass


@pytest.mark.parametrize("row", list(BRANCH_NAMES))
def test_a_branch_name_is_read_only_where_it_cannot_leave_the_directory(
    git, tmp_path: Path, row: str
):
    """Rule 15.5: the name after ``refs/heads/`` in ``HEAD``, split at ``/``, must have no
    empty, ``.`` or ``..`` segment and hold no ``\\``, ``:`` or NUL; else no repository,
    whatever file the name would reach (the unfixed reader read ``a//b`` as ``a/b``,
    ``./a`` as ``a``, and the files ``a\\b`` and ``a:b``, each a commit under a name git
    refuses). Every name git takes is read: ``@`` and ``a./b`` included. The rows git
    refuses and the reader still reads are rule 18's gap; git's own answer is held
    beside each row."""
    name, planted, reads, git_accepts = BRANCH_NAMES[row]
    if row == "a-segment-ending-in-a-dot" and sys.platform == "win32":
        pytest.skip("Windows trims a segment's trailing dot: rule 18's gap")
    root = _repository(git, tmp_path / "repo")
    (root / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "two")
    other = git(root, "rev-parse", "HEAD")
    git(root, "reset", "-q", "--hard", "HEAD~1")
    assert git(root, "rev-parse", "HEAD") != other
    heads = root / ".git" / "refs" / "heads"
    for path in planted:
        _plant(heads, path, other)
    if git_accepts is not None:
        accepted = git(root, "check-ref-format", f"refs/heads/{name}", check=False)
        assert (accepted is not None) is git_accepts
    (root / ".git" / "HEAD").write_bytes(
        b"ref: refs/heads/" + name.encode("utf-8") + b"\n"
    )
    found = read_work_tree(root / "docs")
    if reads:
        assert isinstance(found, WorkTree), found
        assert found.commit == other
        assert found.branch == name
    else:
        assert found == NoWorkTree()


def test_a_branch_name_cannot_lead_to_another_repository(git, tmp_path: Path):
    """Rule 15.5: ``HEAD`` naming ``refs/heads/../../../../other/.git/refs/heads/main``
    reaches, joined to the common directory, ANOTHER repository's loose ref: the
    unfixed reader wrote that repository's commit, under that string as the branch,
    where git finds no commit. The name's ``..`` segments give no repository. Controls:
    each repository read from its own ``HEAD``."""
    root = _repository(git, tmp_path / "repo")
    other = _repository(git, tmp_path / "other")
    (other / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(other, "add", ".")
    git(other, "commit", "-q", "-m", "two")
    assert _read(root / "docs").commit == git(root, "rev-parse", "HEAD")
    assert _read(other / "docs").commit == git(other, "rev-parse", "HEAD")
    assert (other / ".git" / "refs" / "heads" / "main").is_file()
    (root / ".git" / "HEAD").write_text(
        "ref: refs/heads/../../../../other/.git/refs/heads/main\n", encoding="utf-8"
    )
    assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
    assert read_work_tree(root / "docs") == NoWorkTree()


# ------------------------------------------------------ 6. the common directory is a repository's


@pytest.mark.parametrize("missing", ["objects", "refs"])
def test_a_git_directory_with_no_objects_or_no_refs_gives_no_repository(
    git, outer: Path, missing: str
):
    """Rule 15.6: ``<common>/objects`` and ``<common>/refs`` must stat as
    directories: a ``.git`` with ``HEAD`` a sha and one of them missing, inside OUTER,
    is no repository (the unfixed reader read it as one; git walks on to OUTER).
    Control: OUTER read from its own ``docs``."""
    assert _remote(_read(outer / "docs")) == {
        "host": "github.com",
        "path": "example-org/OUTER",
    }
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    for name in ("objects", "refs"):
        if name != missing:
            (dot_git / name).mkdir(parents=True)
    (dot_git / "HEAD").write_text("c" * 40 + "\n", encoding="utf-8")
    assert _toplevel(git, docs) == outer.resolve()
    assert read_work_tree(docs) == NoWorkTree()


def test_a_repo_tool_git_directory_of_links_is_a_repository(git, tmp_path: Path):
    """Rule 15.6's control (the repo tool's shape, against a reader that tests
    ``objects`` and ``refs`` with ``lstat``): a ``.git`` directory whose ``config``, ``objects``,
    ``refs``, ``packed-refs``, ``hooks``, ``info`` and ``logs`` are links into a store,
    ``HEAD`` a regular file: a repository, its remote read through the link. Written by
    hand from a real repository, so no git version decides its shape."""
    root = _repository(git, tmp_path / "repo")
    git(root, "pack-refs", "--all")
    sha = git(root, "rev-parse", "HEAD")
    store = tmp_path / "store"
    shutil.move(str(root / ".git"), str(store))
    (root / ".git").mkdir()
    shutil.copy(store / "HEAD", root / ".git" / "HEAD")
    for name in ("config", "objects", "refs", "packed-refs", "hooks", "info", "logs"):
        if (store / name).exists():
            _symlink(
                root / ".git" / name, store / name, directory=(store / name).is_dir()
            )
    assert git(root, "rev-parse", "HEAD") == sha
    found = _read(root / "docs")
    assert found.commit == sha
    assert found.branch == "main"
    assert _remote(found) == REMOTE_REDUCED


# ------------------------------------------------------------- 7. no git directory on the way


@pytest.mark.parametrize("inside", [".git", ".git/docs"])
def test_a_source_directory_inside_a_git_directory_gives_no_repository(
    git, outer: Path, inside: str
):
    """Rule 15.7: a directory between the start and the root (the start included)
    holding ``HEAD``, ``objects/`` and ``refs/`` gives no repository: a start inside
    ``<repo>/.git`` (the unfixed reader wrote ``repo_path`` ``.git/docs``). git gives
    the commit and refuses ``--show-toplevel``. Control: OUTER's ``docs``."""
    assert _read(outer / "docs").repo_path == "docs"
    directory = outer / inside
    directory.mkdir(exist_ok=True)
    assert git(directory, "rev-parse", "--show-toplevel", check=False) is None
    assert read_work_tree(directory) == NoWorkTree()


@pytest.mark.parametrize("inside", ["bare.git/docs", "bare.git"])
def test_a_source_directory_in_a_bare_repository_gives_no_repository(
    git, outer: Path, tmp_path: Path, inside: str
):
    """Rule 15.7: inside a BARE repository nested in a work tree, no repository (the
    unfixed reader gave the enclosing work tree, ``repo_path`` through the bare
    directory; git gives the bare repository's commit). Control: the work tree's own
    ``docs``, the bare repository beside it, gives the work tree. git is asked with
    ``safe.bareRepository=all``, so that its answer does not hang on the build's
    default (``explicit`` in a git built with its 3.0 changes)."""
    other = _repository(git, tmp_path / "other")
    git(tmp_path, "clone", "-q", "--bare", str(other), str(outer / "bare.git"))
    directory = outer / inside
    directory.mkdir(exist_ok=True)
    bare_commit = git(directory, "-c", "safe.bareRepository=all", "rev-parse", "HEAD")
    assert bare_commit == git(other, "rev-parse", "HEAD")
    found = _read(outer / "docs")
    assert found.commit == git(outer, "rev-parse", "HEAD")
    assert _remote(found) == {"host": "github.com", "path": "example-org/OUTER"}
    assert read_work_tree(directory) == NoWorkTree()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_git_directory_of_links_on_the_way_gives_no_repository(
    git, outer: Path, tmp_path: Path, how: str
):
    """Rule 15.7 (against a reader that tested ``objects`` and ``refs`` by
    ``lstat``): a directory between the start and the root holding ``HEAD`` (a sha),
    and ``objects`` and ``refs`` as LINKS to directories (the repo tool's shape of a git
    directory), is a git directory on the way: ``stat`` follows the links, so no
    repository, never OUTER (git takes it for a bare repository). The stand-in answers
    a link for each ``lstat``; the real construction makes the links. Control: OUTER's
    own ``docs``."""
    assert _read(outer / "docs").repo_path == "docs"
    vendored = outer / "vendored"
    (vendored / "docs").mkdir(parents=True)
    (vendored / "HEAD").write_text("c" * 40 + "\n", encoding="utf-8")
    files = StandIn()
    for name in ("objects", "refs"):
        if how == "stand-in":
            (vendored / name).mkdir()
            files.link(vendored / name)
        else:
            (tmp_path / "store" / name).mkdir(parents=True)
            _symlink(vendored / name, tmp_path / "store" / name, directory=True)
    assert _where(files, vendored / "docs") == NoWorkTree()


def test_a_directory_with_head_and_objects_but_no_refs_is_on_the_way(git, outer: Path):
    """Rule 15.7 (against a reader that needed ``objects/`` alone): a directory between
    the start and the root holding ``HEAD`` and ``objects/`` and no ``refs/`` is no git
    directory: the enclosing repository, OUTER, as git reads it."""
    directory = outer / "d"
    (directory / "docs").mkdir(parents=True)
    (directory / "HEAD").write_text("c" * 40 + "\n", encoding="utf-8")
    (directory / "objects").mkdir()
    assert _toplevel(git, directory / "docs") == outer.resolve()
    assert _read(directory / "docs").repo_path == "d/docs"


def test_test_7_examines_refs_where_there_is_no_objects(outer: Path):
    """Rule 15.7 (against a reader that examined ``refs`` only where ``objects`` is a
    directory): where ``D/HEAD`` is there, ``D/objects`` and ``D/refs`` are BOTH
    ``stat``\\ ed, and an error on either is no repository: no ``objects``, and ``refs``
    failing with ``EACCES`` (the stand-in): no repository, never OUTER. Control:
    ``refs`` that can be examined: OUTER."""
    directory = outer / "d"
    (directory / "docs").mkdir(parents=True)
    (directory / "HEAD").write_text("c" * 40 + "\n", encoding="utf-8")
    (directory / "refs").mkdir()
    assert _read(directory / "docs").repo_path == "d/docs"
    files = StandIn().fail("stat", directory / "refs", errno.EACCES)
    assert _where(files, directory / "docs") == NoWorkTree()


# ------------------------------------------------------------- 8. the work tree is the root


@pytest.mark.parametrize("value", ["true", "maybe", "TRUE", "", None])
def test_core_bare_other_than_false_gives_no_repository(
    git, tmp_path: Path, value: str | None
):
    """Rule 15.8: the last ``core.bare`` of the main work tree's configuration
    must be ``false`` (ASCII-case-insensitive): ``true``, ``maybe``, an empty value and
    a key with no value (git reads that as true) give no repository (the unfixed
    reader read a work tree). Control: ``False``."""
    root = _repository(git, tmp_path / "repo")
    config = root / ".git" / "config"
    text = config.read_text(encoding="utf-8")
    config.write_text(text + "[core]\n\tbare = False\n", encoding="utf-8")
    assert _read(root / "docs").commit == git(root, "rev-parse", "HEAD")
    line = "\tbare\n" if value is None else f"\tbare = {value}\n"
    config.write_text(text + "[core]\n" + line, encoding="utf-8")
    assert read_work_tree(root / "docs") == NoWorkTree()


def test_core_worktree_naming_another_directory_gives_no_repository(
    git, tmp_path: Path
):
    """Rule 15.8: ``core.worktree`` in the main work tree's config naming a SIBLING
    gives no repository (git's work tree is the sibling; the unfixed reader took the
    directory holding ``.git``). Controls: the submodule (``test_a_submodule_is_its_own_
    work_tree``) and the value naming the root itself, relative and absolute."""
    root = _repository(git, tmp_path / "repo")
    (tmp_path / "sibling").mkdir()
    for value in ("..", str(root)):
        git(root, "config", "core.worktree", value)
        assert _read(root / "docs").repo_path == "docs"
    git(root, "config", "core.worktree", "../../sibling")
    assert _toplevel(git, root / ".git") == (tmp_path / "sibling").resolve()
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("spelling", ["the-gitdir", "core.worktree"])
def test_core_worktree_through_a_link_names_the_root(
    git, tmp_path: Path, spelling: str
):
    """Rule 15.8's control (against a reader that compared path strings): "the root"
    is decided by identity (``os.path.samestat``), never by a path's text. A
    submodule whose ``.git`` names its git directory through a symbolic link to the
    superproject (``the-gitdir``), or whose ``core.worktree`` is absolute through that
    link (``core.worktree``), is its own work tree: a string comparison would refuse
    both."""
    sub = _repository(git, tmp_path / "sub")
    top = _repository(git, tmp_path / "top")
    git(top, "submodule", "add", "-q", sub.as_uri(), "sub")
    link = tmp_path / "link"
    _symlink(link, top, directory=True)
    inside = top / "sub"
    modules = link / ".git" / "modules" / "sub"
    if spelling == "the-gitdir":
        # with ``/``, as git writes a ``.git`` file on every platform
        _replace_file(inside / ".git", f"gitdir: {modules.as_posix()}\n".encode())
    else:
        git(inside, "config", "core.worktree", str(link / "sub"))
    assert git(inside, "rev-parse", "HEAD") == git(sub, "rev-parse", "HEAD")
    found = _read(inside / "docs")
    assert found.commit == git(sub, "rev-parse", "HEAD")
    assert found.repo_path == "docs"


def test_core_worktree_naming_a_missing_directory_gives_no_repository(
    git, tmp_path: Path
):
    """Rule 15.8 (against a reader that took a ``core.worktree`` naming nothing for
    the root): the directory ``core.worktree`` names must ``stat`` as a directory: one that
    is not there gives no repository (git cannot enter it). Control: the value naming
    the root."""
    root = _repository(git, tmp_path / "repo")
    git(root, "config", "core.worktree", "..")
    assert _read(root / "docs").repo_path == "docs"
    with (root / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write("[core]\n\tworktree = ../../missing\n")
    assert read_work_tree(root / "docs") == NoWorkTree()


def test_a_linked_work_tree_s_own_core_worktree_is_joined_to_its_git_directory(
    git, tmp_path: Path
):
    """Rule 15.8 (against a reader that joined ``core.worktree`` to the COMMON
    directory): a linked work tree whose own ``config.worktree`` sets a correct
    RELATIVE ``core.worktree`` (under ``extensions.worktreeConfig``) is a repository:
    the value is joined to ITS git directory, as git joins it."""
    main = _repository(git, tmp_path / "main")
    git(main, "config", "extensions.worktreeConfig", "true")
    wt = tmp_path / "wt"
    git(main, "worktree", "add", "-q", "-b", "feat", str(wt))
    git_dir = main / ".git" / "worktrees" / "wt"
    git(wt, "config", "--worktree", "core.worktree", os.path.relpath(wt, git_dir))
    assert "worktree" in (git_dir / "config.worktree").read_text(encoding="utf-8")
    assert _toplevel(git, wt / "docs") == wt.resolve()
    found = _read(wt / "docs")
    assert found.branch == "feat"
    assert found.repo_path == "docs"


def _worktree_config(git, root: Path, value: str = "true") -> Path:
    git(root, "config", "extensions.worktreeConfig", value)
    return root / ".git" / "config.worktree"


def test_config_worktree_naming_another_work_tree_gives_no_repository(
    git, tmp_path: Path
):
    """Rule 15.8: with ``extensions.worktreeConfig =
    true``, ``config.worktree`` is read after the common ``config``; a ``core.worktree``
    there naming another directory gives no repository (the unfixed reader never opened
    it and named a wrong work tree). Control: the same file naming the root itself."""
    root = _repository(git, tmp_path / "repo")
    (tmp_path / "elsewhere").mkdir()
    config_worktree = _worktree_config(git, root)
    config_worktree.write_text("[core]\n\tworktree = ..\n", encoding="utf-8")
    assert _read(root / "docs").repo_path == "docs"
    config_worktree.write_text("[core]\n\tworktree = ../../elsewhere\n", "utf-8")
    assert _toplevel(git, root / ".git") == (tmp_path / "elsewhere").resolve()
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("value", ["yes", "1", ""])
def test_worktree_config_neither_true_nor_false_gives_no_repository(
    git, tmp_path: Path, value: str
):
    """Rule 15.8: ``extensions.worktreeConfig`` set to anything but
    ``true`` or ``false`` (ASCII-case-insensitive) gives no repository. Control:
    ``FALSE``, with a ``config.worktree`` whose contents would refuse: not read."""
    root = _repository(git, tmp_path / "repo")
    config_worktree = _worktree_config(git, root, "FALSE")
    config_worktree.write_text("[core]\n\tbare = true\n", encoding="utf-8")
    assert _read(root / "docs").repo_path == "docs"
    _worktree_config(git, root, value)
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_an_unreadable_config_worktree_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Rules 15.3 and 15.8: ``config.worktree``, when selected, is read like any other file:
    one that cannot be read gives no repository. Control: absent, it is an empty
    file."""
    root = _repository(git, tmp_path / "repo")
    config_worktree = _worktree_config(git, root)
    assert not config_worktree.exists()
    assert _read(root / "docs").repo_path == "docs"
    config_worktree.write_text("[core]\n\tsparseCheckout = true\n", encoding="utf-8")
    if how == "stand-in":
        files = StandIn().fail("read", config_worktree, errno.EACCES)
        assert _where(files, root / "docs") == NoWorkTree()
    else:
        with _unreadable(config_worktree):
            assert read_work_tree(root / "docs") == NoWorkTree()


def test_a_config_that_breaks_the_grammar_gives_no_repository(git, tmp_path: Path):
    """Rule 15.8: the work-tree configuration is read with rule 16's grammar; a file a
    line of which breaks it cannot say where the work tree is: no repository (git
    refuses the repository too: "bad config line"). Control: the line in a comment."""
    root = _repository(git, tmp_path / "repo")
    config = root / ".git" / "config"
    text = config.read_text(encoding="utf-8")
    config.write_text(text + "# [core\n", encoding="utf-8")
    assert _read(root / "docs").repo_path == "docs"
    config.write_text(text + "[core\n", encoding="utf-8")
    assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
    assert read_work_tree(root / "docs") == NoWorkTree()


# ------------------------------------------------------------------- 16.9 the remote


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param("[include]\n\tpath = more.conf\n", id="include"),
        pytest.param(
            '[includeIf "gitdir:/nowhere/"]\n\tpath = /nowhere/credentials.conf\n',
            id="includeIf",
        ),
    ],
)
def test_an_include_leaves_the_remote_out(git, tmp_path: Path, lines: str):
    """Rule 16.9: a file of the configuration that holds an
    ``[include]`` or ``[includeIf "..."]`` section with a ``path`` gives NO REMOTE,
    never no repository: the reader opens no file outside the git directory and
    evaluates no condition, and an included file can set the url. The cause is named
    for the writer's finding. Control: the same repository without it."""
    root = _repository(git, tmp_path / "repo")
    assert _remote(_read(root / "docs")) == REMOTE_REDUCED
    with (root / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write(lines)
    found = _read(root / "docs")
    assert found.commit == git(root, "rev-parse", "HEAD")
    assert found.origin_url is None
    assert found.origin_dropped == "include"


@pytest.mark.parametrize(
    ("instead_of", "dropped"),
    [
        pytest.param("https://github.com/", "insteadOf", id="a-prefix"),
        pytest.param(REMOTE, "insteadOf", id="the-whole-url"),
        pytest.param("git@github.com:", None, id="not-a-prefix"),
        pytest.param("https://github.com/example-org/other", None, id="longer-path"),
    ],
)
def test_an_insteadof_prefix_of_the_url_leaves_the_remote_out(
    git, tmp_path: Path, instead_of: str, dropped: str | None
):
    """Rule 16.9: an ``insteadOf`` value of any ``url.<base>`` section that is a byte
    prefix of the url gives no remote (git rewrites the url to ``<base>``); one that is
    not a prefix changes nothing (GitHub's submodule line ``insteadOf =
    git@github.com:`` beside an https url: the remote is kept)."""
    root = _repository(git, tmp_path / "repo")
    git(root, "config", "url.https://mirror.example.org/.insteadOf", instead_of)
    found = _read(root / "docs")
    assert found.origin_dropped == dropped
    assert _remote(found) == (None if dropped else REMOTE_REDUCED)


@pytest.mark.parametrize("selected", ["true", "false"])
def test_the_url_is_read_from_config_worktree_when_it_is_selected(
    git, tmp_path: Path, selected: str
):
    """Rule 16.9: the url is read from the common ``config`` then ``config.worktree``
    as one sequence of items -- only when ``extensions.worktreeConfig`` is ``true``. An
    empty ``url`` there resets the list. Control: ``false``, the common url."""
    root = _repository(git, tmp_path / "repo")
    _worktree_config(git, root, selected).write_text(
        '[remote "origin"]\n\turl =\n\turl = https://gitlab.example.com/g/wt.git\n',
        encoding="utf-8",
    )
    found = _read(root / "docs")
    if selected == "true":
        # git before 2.46 reads the empty url as a url, not a reset: not asked
        assert _remote(found) == {"host": "gitlab.example.com", "path": "g/wt"}
    else:
        assert _remote(found) == REMOTE_REDUCED


# --------------------------------------------------------------------- stripping (15)

#: What a git file may end in that Python's ``str.strip()`` strips and the contract does
#: not: only space, tab, CR and LF are stripped.
TRAILERS = {"form-feed": chr(0x0C), "next-line": chr(0x85), "no-break-space": chr(0xA0)}


@pytest.mark.parametrize("trailer", list(TRAILERS))
@pytest.mark.parametrize("where", [".git-file", "commondir", "HEAD", "loose-ref"])
def test_only_space_tab_cr_and_lf_are_stripped(
    git, tmp_path: Path, where: str, trailer: str
):
    """Rule 15 (against a reader that stripped Unicode white space): a ``.git``
    file and ``commondir`` lose their trailing LF and CR alone, ``HEAD`` and a loose
    ref their trailing space, tab, CR and LF alone, so one that ends in a form feed,
    U+0085 (NEXT LINE) or U+00A0 (NO-BREAK SPACE) names no git directory, no common
    directory, no branch file, no sha: no repository. Each in a linked work tree, whose
    every one of the four the reader reads; control: that work tree as git wrote it."""
    main = _repository(git, tmp_path / "main")
    wt = tmp_path / "wt"
    git(main, "worktree", "add", "-q", "-b", "feat", str(wt))
    assert _read(wt / "docs").branch == "feat"
    git_dir = main / ".git" / "worktrees" / "wt"
    path = {
        ".git-file": wt / ".git",
        "commondir": git_dir / "commondir",
        "HEAD": git_dir / "HEAD",
        "loose-ref": main / ".git" / "refs" / "heads" / "feat",
    }[where]
    text = path.read_bytes().rstrip(b"\r\n")
    _replace_file(path, text + TRAILERS[trailer].encode("utf-8"))
    assert read_work_tree(wt / "docs") == NoWorkTree()


# ------------------------------------------------------------- 9. repo_path's spelling


class _CaseFolding(StandIn):
    """A case-insensitive file system under ``base``, as Python sees APFS: a path
    spelled in any case reaches the stored entry, the strict resolution keeps the
    spelling given, and a listing shows the stored names."""

    def __init__(self, base: Path) -> None:
        super().__init__()
        self.base = str(base)

    def _fold(self, path: str) -> str:
        if not path.startswith(self.base + os.sep):
            return path
        folded = self.base
        for segment in path[len(self.base) + 1 :].split(os.sep):
            names = os.listdir(folded)
            if segment not in names:
                segment = next(
                    (n for n in names if n.lower() == segment.lower()), segment
                )
            folded = os.path.join(folded, segment)
        return folded

    def realpath(self, path: str) -> str:
        super().realpath(self._fold(path))
        return path

    def lstat(self, path: str) -> os.stat_result:
        return super().lstat(self._fold(path))

    def stat(self, path: str) -> os.stat_result:
        return super().stat(self._fold(path))

    def read(self, path: str) -> bytes:
        return super().read(self._fold(path))

    def listdir(self, path: str) -> list[str]:
        return super().listdir(self._fold(path))


def _case_insensitive(directory: Path) -> bool:
    return (directory.parent / directory.name.upper()).exists()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_repo_path_is_spelled_as_the_file_system_stores_it(
    git, tmp_path: Path, how: str
):
    """Rule 15.9: on a case-insensitive file system, a start spelled in another case
    (``REPO/DOCS/Sub``) writes ``repo_path`` as stored (``docs/sub``), each segment
    re-spelled as its parent lists it (the unfixed reader wrote ``DOCS/Sub``, the given
    spelling, which another resolver does not keep). The stand-in folds case on every
    platform; the real construction needs a case-insensitive file system (macOS's APFS
    and Windows' NTFS by default; Linux's are case-sensitive)."""
    root = _repository(git, tmp_path / "repo")
    (root / "docs" / "sub").mkdir()
    start = tmp_path / "REPO" / "DOCS" / "Sub"
    if how == "stand-in":
        found = _where(_CaseFolding(tmp_path), start)
    else:
        if not _case_insensitive(root):
            pytest.skip("this file system is case-sensitive: REPO is another name")
        found = read_work_tree(start)
    assert isinstance(found, WorkTree), found
    assert found.repo_path == "docs/sub"
    assert found.commit == git(root, "rev-parse", "HEAD")


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_core_worktree_names_the_root_whatever_the_start_s_case(
    git, tmp_path: Path, how: str
):
    """Rule 15.8's control (against a reader that compared resolved path STRINGS): a
    submodule (``core.worktree = ../../../sub``) whose start is spelled in another case
    (``TOP/SUB/DOCS``) on a case-insensitive file system is its own work tree. Python's
    strict resolution keeps the spelling given, so the root's text and the resolved
    ``core.worktree``'s differ; their identity does not."""
    sub = _repository(git, tmp_path / "sub-up")
    top = _repository(git, tmp_path / "top")
    git(top, "submodule", "add", "-q", sub.as_uri(), "sub")
    start = tmp_path / "TOP" / "SUB" / "DOCS"
    if how == "stand-in":
        found = _where(_CaseFolding(tmp_path), start)
    else:
        if not _case_insensitive(top):
            pytest.skip("this file system is case-sensitive: TOP is another name")
        found = read_work_tree(start)
    assert isinstance(found, WorkTree), found
    assert found.commit == git(top / "sub", "rev-parse", "HEAD")
    assert found.repo_path == "docs"
